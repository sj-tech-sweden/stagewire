"""Mic plan REST + Link-protocol tests.

The invariant under test throughout: reading the rundown and recomputing never change the channel
list or Ontime; only an explicit accept does, and only for the proposal the caller names.
"""

import asyncio
import json
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.websockets import WebSocketDisconnect

from app.core import db as db_mod
from app.domains.micplan import service
from app.domains.sync.ws import sync_utility_ws
from app.main import app

BASE = "/api/v1"

CUSTOM_FIELDS = {
    "Ljud": {"type": "text", "label": "Ljud"},
    "Solist": {"type": "text", "label": "Solist"},
    "Pianist": {"type": "text", "label": "Pianist"},
}


def _event(event_id, title, solist=None, pianist=None, ljud=None):
    custom = {}
    if solist is not None:
        custom["Solist"] = solist
    if pianist is not None:
        custom["Pianist"] = pianist
    if ljud is not None:
        custom["Ljud"] = ljud
    return {"id": event_id, "type": "event", "title": title, "cue": "1", "custom": custom}


def _rundown_payload(job_id, list_id, events, *, ok=True, revision=7, custom_fields=None):
    return {
        "request_id": "",
        "job_id": str(job_id),
        "list_id": str(list_id),
        "ok": ok,
        "rundown_id": "r1",
        "loaded": True,
        "rundowns": [{"id": "r1", "title": "Default"}],
        "custom_fields": custom_fields or CUSTOM_FIELDS,
        "rundown": {
            "id": "r1",
            "revision": revision,
            "order": [e["id"] for e in events],
            "flatOrder": [e["id"] for e in events],
            "entries": {e["id"]: e for e in events},
        },
    }


# Anna and Bo share song 1, Bo and Cia song 2: Bo needs a mic of their own, Anna and Cia can share.
SHOW = [
    _event("s1", "One", solist="Anna, Bo", ljud="Fiol"),
    _event("s2", "Two", solist="Bo & Cia"),
    _event("s3", "Three", solist="Dan"),
]


@pytest.fixture
async def client(auth_headers):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers
    ) as c:
        yield c


async def _setup(client, *, mics=2, tick=2, ontime=True):
    """A job with one channel list of ``mics`` channels, ``tick`` of them ticked, plus a utility."""
    job_id = (await client.post(f"{BASE}/jobs", json={"title": "Mic plan"})).json()["id"]
    g = f"{BASE}/jobs/{job_id}/graph"
    list_id = (await client.post(f"{g}/lists", json={"name": "FOH"})).json()["id"]
    channels = []
    for n in range(1, mics + 1):
        res = await client.post(f"{g}/lists/{list_id}/channels", json={"source_label": f"Mic {n}"})
        assert res.status_code == 201, res.text
        channels.append(res.json())
    for channel in channels[:tick]:
        await _patch_attrs(client, job_id, channel, {"mic_plan_applicable": True})
    utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Venue Link"})).json()
    if ontime:
        res = await client.patch(
            f"{BASE}/sync/utilities/{utility['id']}/settings",
            json={"domains": ["audio", "ontime"], "ontime_base_url": "http://ontime:4001"},
        )
        assert res.status_code == 200, res.text
    return job_id, list_id, [c["id"] for c in channels], utility


async def _patch_attrs(client, job_id, channel, attributes):
    current = await _device(client, job_id, channel["id"])
    res = await client.patch(
        f"{BASE}/jobs/{job_id}/graph/devices/{channel['id']}",
        json={"attributes": attributes, "expected_revision": current["revision"]},
    )
    assert res.status_code == 200, res.text
    return res.json()


async def _device(client, job_id, device_id):
    devices = (await client.get(f"{BASE}/jobs/{job_id}/graph")).json()["devices"]
    return next(d for d in devices if d["id"] == device_id)


async def _configure(client, job_id, list_id, utility_id, **overrides):
    body = {
        "utility_id": utility_id,
        "solist_field": "Solist",
        "write_field": "Ljud",
        "roles": [],
        "ignored": [],
    }
    body.update(overrides)
    res = await client.put(f"{BASE}/jobs/{job_id}/mic-plan/{list_id}/config", json=body)
    assert res.status_code == 200, res.text
    return res.json()


async def _ingest(utility_id, job_id, list_id, events=SHOW, **kw):
    async with db_mod.SessionLocal() as db:
        return await service.ingest_rundown(
            db, UUID(utility_id), _rundown_payload(job_id, list_id, events, **kw)
        )


def _plan(job_id, list_id):
    return f"{BASE}/jobs/{job_id}/mic-plan/{list_id}"


@pytest.fixture
def sent(monkeypatch):
    """Capture what the API would send to Link instead of needing a live socket."""
    messages: list[tuple[str, dict]] = []

    async def fake(utility_id, message):
        messages.append((message["type"], message["payload"]))

    monkeypatch.setattr("app.domains.micplan.router.publish_utility_event", fake)
    return messages


# --- read + config -------------------------------------------------------------------------


async def test_get_lists_the_channels_with_their_tick_state_and_has_no_proposal(client):
    job_id, list_id, ids, _ = await _setup(client, mics=3, tick=2)
    state = (await client.get(_plan(job_id, list_id))).json()
    assert [c["applicable"] for c in state["channels"]] == [True, True, False]
    assert [c["label"] for c in state["channels"]] == ["Mic 1", "Mic 2", "Mic 3"]
    assert state["proposal"] is None and state["people"] == []
    assert state["overview"] == {"source": "none", "mics": [], "songs": []}
    assert state["config"]["solist_field"] == "Solist"
    assert state["config"]["roles"] == [{"field": "Pianist", "channel_id": None}]


async def test_plan_for_a_list_that_is_not_in_the_job_is_404(client):
    job_id, *_ = await _setup(client)
    res = await client.get(_plan(job_id, "00000000-0000-0000-0000-000000000000"))
    assert res.status_code == 404


async def test_only_utilities_with_ontime_enabled_can_be_chosen(client):
    job_id, list_id, _, utility = await _setup(client, ontime=False)
    res = await client.put(
        f"{_plan(job_id, list_id)}/config",
        json={"utility_id": utility["id"], "solist_field": "Solist", "write_field": "Ljud"},
    )
    assert res.status_code == 422
    state = (await client.get(_plan(job_id, list_id))).json()
    assert utility["id"] not in {u["id"] for u in state["utilities"]}


async def test_a_utility_reports_ontime_support_only_after_its_hello_says_so(client):
    # An older Link silently ignores every ontime.* message, so the tab needs to tell "this Link
    # cannot do it" apart from "this Link has not answered yet".
    job_id, list_id, _, utility = await _setup(client)

    def mine(state):
        return next(u for u in state["utilities"] if u["id"] == utility["id"])

    assert mine((await client.get(_plan(job_id, list_id))).json())["supports_ontime"] is False

    # Drive the handler on the test's own loop instead of a TestClient websocket portal: this
    # file's REST client already runs on the pytest loop, and mixing it with TestClient's second
    # (portal) loop is what cancels an aiosqlite rollback and hangs its shutdown on Python 3.15.
    # record_hello commits before the handler returns, so no live-socket polling is needed.
    await _run_socket(
        _ScriptedSocket(
            utility["token"],
            [
                {
                    "type": "sync.hello",
                    "payload": {
                        "platform": "x",
                        "version": "1",
                        "capabilities": {"ontime": True},
                    },
                }
            ],
        )
    )
    assert mine((await client.get(_plan(job_id, list_id))).json())["supports_ontime"] is True


async def test_plan_utilities_expose_capabilities_for_fade_gating(client):
    # The presets UI reads the Link protocol from the plan's utility list to gate fading. Without
    # it the fade controls stay disabled even on an up-to-date Link.
    from app.domains.sync.schemas import LATEST_LINK_PROTOCOL

    job_id, list_id, _, utility = await _setup(client)

    def mine(state):
        return next(u for u in state["utilities"] if u["id"] == utility["id"])

    # Same direct-handler pattern as the ontime-support test above: one event loop for both the
    # socket and the REST reads, so TestClient's portal teardown is never involved.
    await _run_socket(
        _ScriptedSocket(
            utility["token"],
            [
                {
                    "type": "sync.hello",
                    "payload": {
                        "platform": "x",
                        "version": "1",
                        "capabilities": {"ontime": True, "protocol": LATEST_LINK_PROTOCOL},
                    },
                }
            ],
        )
    )
    assert (
        mine((await client.get(_plan(job_id, list_id))).json())["capabilities"]["protocol"]
        == LATEST_LINK_PROTOCOL
    )


async def test_a_role_channel_must_belong_to_the_list(client):
    job_id, list_id, _, utility = await _setup(client)
    res = await client.put(
        f"{_plan(job_id, list_id)}/config",
        json={
            "utility_id": utility["id"],
            "roles": [{"field": "Pianist", "channel_id": "00000000-0000-0000-0000-000000000001"}],
        },
    )
    assert res.status_code == 422


async def test_saving_config_tells_link_to_watch_and_normalises_ignored_names(client, sent):
    job_id, list_id, _, utility = await _setup(client)
    state = await _configure(client, job_id, list_id, utility["id"], ignored=["  X ", "x", "Y"])
    assert state["config"]["ignored"] == ["x", "y"]
    kinds = [kind for kind, _ in sent]
    assert "ontime.watch" in kinds
    watch = next(p for k, p in sent if k == "ontime.watch")
    assert watch["watches"] == [{"job_id": job_id, "list_id": list_id, "rundown_id": ""}]


async def test_fetch_needs_a_utility_and_then_publishes_the_request(client, sent):
    job_id, list_id, _, utility = await _setup(client)
    assert (await client.post(f"{_plan(job_id, list_id)}/fetch")).status_code == 409
    await _configure(client, job_id, list_id, utility["id"])
    res = await client.post(f"{_plan(job_id, list_id)}/fetch")
    assert res.status_code == 202
    # saving the config also asks Link to read; the explicit fetch is the latest request
    request = [p for k, p in sent if k == "ontime.fetch"][-1]
    assert request["request_id"] == res.json()["request_id"]
    assert request["job_id"] == job_id and request["list_id"] == list_id
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["last_fetch"]["pending"] is True


# --- ingest builds a proposal but writes nothing --------------------------------------------


async def test_a_rundown_produces_a_proposal_and_leaves_the_channels_untouched(client):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)

    state = (await client.get(_plan(job_id, list_id))).json()
    proposal = state["proposal"]
    assert proposal and proposal["feasible"]
    assert {p["key"] for p in state["people"]} == {"anna", "bo", "cia", "dan"}
    by_person = {a["person"]: a["channel_id"] for a in proposal["assignments"]}
    # nobody who sings with Bo shares Bo's mic
    assert by_person["Bo"] != by_person["Anna"] and by_person["Bo"] != by_person["Cia"]

    # the preview shows exactly what Ljud would become, keeping the existing text
    song = next(s for s in proposal["songs"] if s["event_id"] == "s1")
    assert song["ljud_before"] == "Fiol"
    assert song["ljud_after"].startswith("Fiol [Mic: Anna:Mic ")
    assert {w["event_id"] for w in proposal["ontime_writes"]} == {"s1", "s2", "s3"}

    # nothing was written to any channel
    for channel_id in ids:
        attrs = (await _device(client, job_id, channel_id))["attributes"]
        assert not attrs.get("performer_name") and not attrs.get("mic_plan_names")

    # the Overview already shows the pending suggestion, song by song (for planning)
    overview = state["overview"]
    assert overview["source"] == "proposal"
    assert [s["event_id"] for s in overview["songs"]] == ["s1", "s2", "s3"]
    placed = {c["name"] for s in overview["songs"] for c in s["cells"]}
    assert placed == {"Anna", "Bo", "Cia", "Dan"}
    assert {m["number"] for m in overview["mics"]} == {
        c["number"] for s in overview["songs"] for c in s["cells"]
    }


async def test_a_failed_read_is_recorded_and_keeps_the_last_good_rundown(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    await _ingest(utility["id"], job_id, list_id, ok=False)
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["last_fetch"]["ok"] is False
    assert state["snapshot"]["song_count"] == 3  # the previous rundown is still there
    assert state["proposal"] is not None


async def test_a_missing_solist_field_is_reported_not_guessed(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"], solist_field="Vokalist")
    await _ingest(utility["id"], job_id, list_id)
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["last_fetch"]["ok"] is False and "Vokalist" in state["last_fetch"]["error"]
    assert state["proposal"] is None


async def test_the_field_names_match_ontime_case_insensitively(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(
        client, job_id, list_id, utility["id"], solist_field="solist", write_field="ljud"
    )
    await _ingest(utility["id"], job_id, list_id)
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["proposal"]["write_key"] == "Ljud"


async def test_another_utility_cannot_report_for_a_plan_it_is_not_bound_to(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    other = (await client.post(f"{BASE}/sync/utilities", json={"name": "Other"})).json()
    assert await _ingest(other["id"], job_id, list_id) is None
    assert (await client.get(_plan(job_id, list_id))).json()["proposal"] is None


async def test_ignored_names_take_no_mic(client):
    job_id, list_id, _, utility = await _setup(client, mics=1, tick=1)
    await _configure(client, job_id, list_id, utility["id"], ignored=["Bo", "Cia", "Dan"])
    await _ingest(utility["id"], job_id, list_id, events=[_event("s1", "One", solist="Anna, Bo")])
    proposal = (await client.get(_plan(job_id, list_id))).json()["proposal"]
    assert [a["person"] for a in proposal["assignments"]] == ["Anna"]


# --- mic preferences -----------------------------------------------------------------------


async def test_mic_preferences_are_stored_cleaned_and_kept_when_a_save_omits_them(client):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=3)
    state = await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        mic_preferences={
            ids[0]: {"person_key": "  Dan ", "priority": 3},  # name stored as a key
            ids[1]: {"person_key": None, "priority": 0},  # says nothing: dropped
            ids[2]: {"person_key": None, "priority": 4},  # a general rank
            "not-a-channel": {"person_key": "x", "priority": 2},  # forgotten
        },
    )
    expected = {
        # one older-style ``priority`` with a person named was the strength of the wish
        ids[0]: {"person_key": "dan", "person_keys": ["dan"], "priority": 0, "strength": 3},
        ids[2]: {"person_key": None, "person_keys": [], "priority": 4, "strength": 0},
    }
    assert state["config"]["mic_preferences"] == expected

    # the connection form and the live-names switch do not send the map: it must survive them
    state = await _configure(client, job_id, list_id, utility["id"], ignored=["Zed"])
    assert state["config"]["mic_preferences"] == expected
    # sending an empty map clears them
    state = await _configure(client, job_id, list_id, utility["id"], mic_preferences={})
    assert state["config"]["mic_preferences"] == {}


async def test_a_priority_out_of_range_is_rejected(client):
    job_id, list_id, ids, utility = await _setup(client)
    res = await client.put(
        f"{BASE}/jobs/{job_id}/mic-plan/{list_id}/config",
        json={
            "utility_id": utility["id"],
            "solist_field": "Solist",
            "write_field": "Ljud",
            "roles": [],
            "ignored": [],
            "mic_preferences": {ids[0]: {"person_key": "dan", "priority": 9}},
        },
    )
    assert res.status_code == 422


async def test_a_mic_preference_steers_the_suggestion(client):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=3)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    before = {
        a["person"]: a["channel_id"]
        for a in (await _proposal(client, job_id, list_id))["assignments"]
    }
    wanted = next(i for i in ids if i != before["Dan"])  # a mic Dan did not get by default

    await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        mic_preferences={wanted: {"person_key": "dan", "priority": 3}},
    )
    after = {
        a["person"]: a["channel_id"]
        for a in (await _proposal(client, job_id, list_id))["assignments"]
    }
    assert after["Dan"] == wanted
    # a preference is only a preference: nobody who sings with Bo shares Bo's mic
    assert after["Bo"] != after["Anna"] and after["Bo"] != after["Cia"]


# --- accept / decline ----------------------------------------------------------------------


async def _proposal(client, job_id, list_id):
    return (await client.get(_plan(job_id, list_id))).json()["proposal"]


async def test_accept_writes_names_to_the_channels_and_sends_the_ontime_write(client, sent):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)

    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 200, res.text
    state = res.json()
    assert state["proposal"] is None
    # once accepted, the Overview reads the accepted plan (what Link follows) instead
    assert state["overview"]["source"] == "accepted"
    assert {c["name"] for s in state["overview"]["songs"] for c in s["cells"]} == {
        "Anna",
        "Bo",
        "Cia",
        "Dan",
    }

    # the channels now carry the plan's names, in performer_name and as plan-owned names
    shown = {c["id"]: c for c in state["channels"]}
    named = [c for c in shown.values() if c["plan_names"]]
    assert sorted(n for c in named for n in c["plan_names"]) == ["Anna", "Bo", "Cia", "Dan"]
    for channel in named:
        assert channel["performer_name"] == ", ".join(channel["plan_names"])
        attrs = (await _device(client, job_id, channel["id"]))["attributes"]
        assert attrs["mic_plan_names"] == channel["plan_names"]

    # and Link got one write per song, guarded by the text the preview saw
    write = next(p for k, p in sent if k == "ontime.write")
    assert write["write_key"] == "Ljud"
    by_event = {w["event_id"]: w for w in write["writes"]}
    assert by_event["s1"]["expected"] == "Fiol"
    assert by_event["s1"]["value"].startswith("Fiol [Mic: ")
    assert by_event["s3"]["expected"] == ""
    # no live Link socket in this test, so the write is queued (a real answer replaces this)
    assert state["last_write"]["status"] == "queued"
    assert state["last_write"]["request_id"] == write["request_id"]


async def test_accept_keeps_a_manual_name_and_never_lends_a_pinned_mic(client, sent):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=3)
    # Pelle plays an instrument with a mic of its own: a hand-typed name on channel 3
    await _patch_attrs(client, job_id, {"id": ids[2]}, {"performer_name": "Pelle"})
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(
        utility["id"],
        job_id,
        list_id,
        events=[_event("s1", "One", solist="Anna, Pelle"), _event("s2", "Two", solist="Bo")],
    )
    proposal = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})

    pinned = await _device(client, job_id, ids[2])
    assert pinned["attributes"]["performer_name"] == "Pelle"  # untouched, nothing appended
    assert not pinned["attributes"].get("mic_plan_names")
    for other in ids[:2]:
        assert "Pelle" not in (
            (await _device(client, job_id, other))["attributes"].get("performer_name") or ""
        )
    write = next(p for k, p in sent if k == "ontime.write")
    s1 = next(w for w in write["writes"] if w["event_id"] == "s1")
    assert "Pelle:Mic 3" in s1["value"]  # the pin is a real mic, so it is in the block


async def test_a_recompute_replaces_only_the_plans_own_names(client, sent):
    job_id, list_id, ids, utility = await _setup(client, mics=2, tick=2)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    first = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": first["id"]})

    # Dan leaves the show; Eva joins. Previously accepted mics are kept for the others.
    events = [
        _event("s1", "One", solist="Anna, Bo"),
        _event("s2", "Two", solist="Bo & Cia"),
        _event("s3", "Three", solist="Eva"),
    ]
    await _ingest(utility["id"], job_id, list_id, events=events, revision=8)
    state = (await client.get(_plan(job_id, list_id))).json()
    proposal = state["proposal"]
    assert proposal is not None
    kept = {a["person"]: a["channel_id"] for a in proposal["assignments"]}
    old = {
        p["display"]: p["accepted_channel_id"] for p in state["people"] if p["accepted_channel_id"]
    }
    for person in ("Anna", "Bo", "Cia"):
        assert kept[person] == old[person]  # accepted mics are stable


async def test_accept_is_refused_when_a_channel_was_edited_after_the_preview(client):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    await _patch_attrs(client, job_id, {"id": ids[0]}, {"performer_name": "Someone typed this"})

    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 409
    attrs = (await _device(client, job_id, ids[0]))["attributes"]
    assert attrs["performer_name"] == "Someone typed this"  # nothing was overwritten
    assert not attrs.get("mic_plan_names")


async def test_accept_names_the_proposal_so_a_stale_id_is_rejected(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    res = await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": "nope"})
    assert res.status_code == 409


async def test_a_plan_that_cannot_give_everyone_a_mic_is_shown_but_not_acceptable(client):
    job_id, list_id, ids, utility = await _setup(client, mics=1, tick=1)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    assert proposal["feasible"] is False and proposal["needed_mics"] == 2
    assert proposal["unassigned"]
    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 409
    assert not (await _device(client, job_id, ids[0]))["attributes"].get("mic_plan_names")


async def test_decline_hides_the_same_suggestion_until_it_is_asked_for_again(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    res = await client.post(
        f"{_plan(job_id, list_id)}/decline", json={"proposal_id": proposal["id"]}
    )
    assert res.json()["proposal"] is None
    await _ingest(utility["id"], job_id, list_id, revision=9)  # a poll with no real change
    assert await _proposal(client, job_id, list_id) is None
    again = await client.post(f"{_plan(job_id, list_id)}/suggest")
    assert again.json()["proposal"] is not None


async def test_role_mic_is_used_only_where_the_person_is_that_songs_pianist(client, sent):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=2)
    piano = ids[2]  # not ticked: a role mic does not have to be in the shared pool
    await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        roles=[{"field": "Pianist", "channel_id": piano}],
    )
    events = [
        _event("s1", "One", solist="Cissi, Anna", pianist="Cissi"),
        _event("s2", "Two", solist="Cissi, Anna", pianist="Julia"),
    ]
    await _ingest(utility["id"], job_id, list_id, events=events)
    proposal = await _proposal(client, job_id, list_id)
    one = next(s for s in proposal["songs"] if s["event_id"] == "s1")
    two = next(s for s in proposal["songs"] if s["event_id"] == "s2")
    assert {u["person"]: u["via"] for u in one["uses"]}["Cissi"] == "role"
    assert {u["person"]: u["via"] for u in two["uses"]}["Cissi"] == "shared"
    assert "Cissi:Mic 3" in one["ljud_after"]  # the piano mic's label, only in song one


async def test_pianists_who_never_sing_are_still_the_performers_of_the_piano_mic(client, sent):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=2)
    piano = ids[2]
    await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        roles=[{"field": "Pianist", "channel_id": piano}],
        ignored=["Ghost"],
    )
    events = [
        _event("s1", "One", solist="Anna", pianist="Julia"),  # Julia plays but does not sing
        _event("s2", "Two", solist="Anna", pianist="Cissi/Julia"),
        _event("s3", "Three", solist="Bo", pianist="Ghost"),  # a hidden name takes no mic
    ]
    await _ingest(utility["id"], job_id, list_id, events=events)
    proposal = await _proposal(client, job_id, list_id)
    change = next(c for c in proposal["channel_changes"] if c["channel_id"] == piano)
    assert change["plan_after"] == ["Julia", "Cissi"]  # in order of first appearance, no Ghost
    assert change["performer_after"] == "Julia, Cissi"
    # the Ljud block still lists only who sings in the song, so the pianist is not in it
    song = next(s for s in proposal["songs"] if s["event_id"] == "s1")
    assert "Julia" not in song["ljud_after"]

    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})
    attrs = (await _device(client, job_id, piano))["attributes"]
    assert attrs["performer_name"] == "Julia, Cissi"

    # The console and the crew both learn who sits at the piano, singing or not. Mic 3 is the piano.
    async with db_mod.SessionLocal() as db:
        (live,) = await service.live_payloads(db, UUID(utility["id"]))
    assert {e["channel_number"]: e["name"] for e in live["songs"]["s1"]}[3] == "Julia"
    assert [
        e["name"] for e in live["songs"]["s3"] if e["channel_number"] == 3
    ] == []  # hidden Ghost
    token = await _share_token(client, job_id)
    plan = (await _crew_plan(job_id, token)).json()["lists"][0]
    one = next(sg for sg in plan["songs"] if sg["event_id"] == "s1")
    piano_row = next(m for m in one["mics"] if m["label"] == "Mic 3")
    anna_row = next(m for m in one["mics"] if m["name"] == "Anna")
    assert piano_row["name"] == "Julia" and piano_row["plays_only"] is True
    assert anna_row["plays_only"] is False
    # and nobody has to hand the piano mic over, so it is never in the next-switch card
    async with db_mod.SessionLocal() as db:
        await service.ingest_now(
            db, UUID(utility["id"]), {"job_id": job_id, "list_id": list_id, "event_id": "s1"}
        )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as crew:
        res = await crew.get(f"{BASE}/jobs/{job_id}/mic-switch", params={"token": token})
    (entry,) = res.json()["lists"]
    assert all(c["label"] != "Mic 3" for c in entry["changes"])
    assert attrs["mic_plan_names"] == ["Julia", "Cissi"]


async def test_a_pianist_already_typed_on_the_piano_channel_is_not_listed_twice(client, sent):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=2)
    piano = ids[2]
    await _patch_attrs(client, job_id, {"id": piano}, {"performer_name": "Julia"})
    await _configure(
        client, job_id, list_id, utility["id"], roles=[{"field": "Pianist", "channel_id": piano}]
    )
    events = [_event("s1", "One", solist="Anna", pianist="Julia / Cissi")]
    await _ingest(utility["id"], job_id, list_id, events=events)
    proposal = await _proposal(client, job_id, list_id)
    change = next(c for c in proposal["channel_changes"] if c["channel_id"] == piano)
    assert change["plan_after"] == ["Cissi"]  # Julia is the user's own name there already
    assert change["performer_after"] == "Julia, Cissi"


# --- Ontime write outcome ------------------------------------------------------------------


async def test_a_write_result_is_recorded_per_song_and_the_stored_rundown_follows(client, sent):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})
    write = next(p for k, p in sent if k == "ontime.write")

    async with db_mod.SessionLocal() as db:
        row = await service.ingest_write_result(
            db,
            UUID(utility["id"]),
            {
                "request_id": write["request_id"],
                "job_id": job_id,
                "list_id": list_id,
                "ok": True,
                "results": [
                    {"event_id": "s1", "status": "written"},
                    {"event_id": "s2", "status": "stale"},
                    {"event_id": "s3", "status": "written"},
                ],
            },
        )
    assert row is not None
    state = (await client.get(_plan(job_id, list_id))).json()
    statuses = {r["event_id"]: r["status"] for r in state["last_write"]["results"]}
    assert statuses == {"s1": "written", "s2": "stale", "s3": "written"}
    assert state["last_write"]["status"] == "done"
    # the song that was written is no longer proposed again; the stale one still is
    pending = {
        w["event_id"]
        for w in (await _proposal(client, job_id, list_id) or {"ontime_writes": []})[
            "ontime_writes"
        ]
    }
    assert "s1" not in pending and "s3" not in pending


async def test_a_write_result_for_an_unknown_request_is_ignored(client, sent):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    async with db_mod.SessionLocal() as db:
        row = await service.ingest_write_result(
            db,
            UUID(utility["id"]),
            {
                "request_id": "forged",
                "job_id": job_id,
                "list_id": list_id,
                "ok": True,
                "results": [],
            },
        )
    assert row is None


async def test_retry_resends_only_what_is_not_yet_in_ontime(client, sent):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})
    first = next(p for k, p in sent if k == "ontime.write")
    sent.clear()

    res = await client.post(f"{_plan(job_id, list_id)}/retry-write")
    assert res.status_code == 200
    retry = next(p for k, p in sent if k == "ontime.write")
    assert retry["request_id"] != first["request_id"]
    assert {w["event_id"] for w in retry["writes"]} == {"s1", "s2", "s3"}


# --- the Link socket -----------------------------------------------------------------------


async def test_link_gets_its_watches_on_connect_and_reports_a_rundown_over_the_socket(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])

    # Direct handler (no TestClient portal): the greeting lands in socket.messages and the rundown
    # is ingested with a fresh session before the handler returns, so both assertions can be made
    # immediately rather than polling over a second event loop.
    socket = _ScriptedSocket(
        utility["token"],
        [{"type": "ontime.rundown", "payload": _rundown_payload(job_id, list_id, SHOW)}],
    )
    await _run_socket(socket)
    watch = next(m for m in socket.messages if m["type"] == "ontime.watch")
    assert watch["payload"]["watches"] == [{"job_id": job_id, "list_id": list_id, "rundown_id": ""}]

    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["proposal"] is not None
    assert state["snapshot"]["song_count"] == 3
    # a rundown message must not have touched any channel
    assert all(not c["plan_names"] for c in state["channels"])


async def test_a_write_result_over_a_long_lived_socket_still_matches_an_accept_made_over_rest(
    client,
):
    # Regression: the utility socket's DB session lives as long as the socket, so rows it loaded
    # for the rundown message were stale by the time the write result arrived (the accept ran in
    # another session). The result was then dropped and the tab stayed on "waiting for Link".
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])

    async def accept_over_rest_then_answer(received):
        # The handler has already ingested the rundown (its own fresh session committed it), so
        # the proposal is readable here on the same loop. Accepting over REST makes the API push
        # an ontime.write to the still-connected socket, which is collected in ``received``.
        proposal = await _proposal(client, job_id, list_id)
        assert proposal is not None
        # The accept goes over REST (a different session); Link is told to write.
        res = await client.post(
            f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
        )
        assert res.status_code == 200, res.text
        write = next(m for m in received if m["type"] == "ontime.write")["payload"]
        return {
            "type": "ontime.write.result",
            "payload": {
                "request_id": write["request_id"],
                "job_id": job_id,
                "list_id": list_id,
                "ok": True,
                "results": [
                    {"event_id": w["event_id"], "status": "written"} for w in write["writes"]
                ],
            },
        }

    socket = _ScriptedSocket(
        utility["token"],
        [
            {"type": "ontime.rundown", "payload": _rundown_payload(job_id, list_id, SHOW)},
            accept_over_rest_then_answer,
        ],
    )
    await _run_socket(socket)
    assert (await client.get(_plan(job_id, list_id))).json()["last_write"]["status"] == "done"


async def test_a_rundown_over_a_long_lived_socket_uses_the_current_config(client):
    # Same staleness, config side: the plan was configured (and fetched once) over the socket,
    # then the user renamed a field over REST. The next rundown must be parsed with the new name.
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    other_fields = {**CUSTOM_FIELDS, "Vokal": {"type": "text", "label": "Vokal"}}
    renamed_show = [
        {
            "id": "s1",
            "type": "event",
            "title": "One",
            "cue": "1",
            "custom": {"Vokal": "Eva", "Solist": "Anna"},
        }
    ]

    async def rename_then_resend(_received):
        await _configure(client, job_id, list_id, utility["id"], solist_field="Vokal")
        payload = _rundown_payload(job_id, list_id, renamed_show)
        payload["custom_fields"] = other_fields
        return {"type": "ontime.rundown", "payload": payload}

    socket = _ScriptedSocket(
        utility["token"],
        [
            {"type": "ontime.rundown", "payload": _rundown_payload(job_id, list_id, SHOW)},
            rename_then_resend,
        ],
    )
    await _run_socket(socket)
    state = (await client.get(_plan(job_id, list_id))).json()
    assert [p["key"] for p in state["people"]] == ["eva"]


# --- "the rundown changed, look again" -------------------------------------------------------


async def _accepted_plan(client, sent):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    await _accept(client, job_id, list_id)
    return job_id, list_id, ids, utility


async def test_a_rundown_that_changes_under_an_accepted_plan_is_flagged(client, sent):
    job_id, list_id, _, utility = await _accepted_plan(client, sent)
    changed = [*SHOW[:2], _event("s3", "Three", solist="Dan, Eva")]  # Eva joins song three
    await _ingest(utility["id"], job_id, list_id, events=changed, revision=9)
    proposal = await _proposal(client, job_id, list_id)
    assert proposal is not None and proposal["reason"] == "rundown"


async def test_the_flag_survives_a_re_sent_rundown_and_the_proposal_keeps_its_id(client, sent):
    # A new id on every recompute would make an open review dialog fail its Accept with "out of
    # date" whenever Link re-sent the same rundown (a reconnect, a poll), and would drop the flag.
    job_id, list_id, _, utility = await _accepted_plan(client, sent)
    changed = [*SHOW[:2], _event("s3", "Three", solist="Dan, Eva")]
    await _ingest(utility["id"], job_id, list_id, events=changed, revision=9)
    first = await _proposal(client, job_id, list_id)
    await _ingest(utility["id"], job_id, list_id, events=changed, revision=10)
    again = await _proposal(client, job_id, list_id)
    assert again["id"] == first["id"] and again["reason"] == "rundown"
    res = await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": first["id"]})
    assert res.status_code == 200, res.text  # the dialog the user had open still works


async def test_an_unchanged_rundown_under_an_accepted_plan_raises_no_flag(client, sent):
    job_id, list_id, _, utility = await _accepted_plan(client, sent)
    # Ontime's revision moved (our own write does that) but nothing the plan reads changed;
    # the songs now carry the block we just wrote, exactly as Link would report them
    write = [p for k, p in sent if k == "ontime.write"][-1]
    written = {w["event_id"]: w["value"] for w in write["writes"]}
    same = [
        _event(e["id"], e["title"], solist=e["custom"].get("Solist"), ljud=written.get(e["id"]))
        for e in SHOW
    ]
    await _ingest(utility["id"], job_id, list_id, events=same, revision=11)
    assert await _proposal(client, job_id, list_id) is None


async def test_the_first_suggestion_for_a_plan_that_was_never_accepted_is_not_flagged(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    await _ingest(utility["id"], job_id, list_id, events=[*SHOW[:2]], revision=9)  # changed
    proposal = await _proposal(client, job_id, list_id)
    assert proposal is not None and not proposal.get("reason")  # nothing accepted to re-check


async def test_the_plan_names_its_list_for_the_notification(client):
    job_id, list_id, *_ = await _setup(client)
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["list_name"] == "FOH"


async def test_reading_a_list_that_was_never_set_up_creates_no_row(client):
    from sqlalchemy import select

    from app.domains.micplan.models import MicPlan

    job_id, list_id, *_ = await _setup(client)
    assert (await client.get(_plan(job_id, list_id))).status_code == 200
    async with db_mod.SessionLocal() as db:
        rows = (await db.scalars(select(MicPlan).where(MicPlan.list_id == UUID(list_id)))).all()
    assert rows == []  # the tab reads every list it shows; only a real change persists a plan


# --- review findings: regression tests -----------------------------------------------------


async def _accept(client, job_id, list_id):
    proposal = await _proposal(client, job_id, list_id)
    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 200, res.text
    return res.json()


async def _deliver_result(utility_id, job_id, list_id, request_id, statuses):
    async with db_mod.SessionLocal() as db:
        return await service.ingest_write_result(
            db,
            UUID(utility_id),
            {
                "request_id": request_id,
                "job_id": job_id,
                "list_id": list_id,
                "ok": True,
                "results": [{"event_id": e, "status": s} for e, s in statuses.items()],
            },
        )


async def test_retry_after_a_stale_result_keeps_the_text_the_user_previewed(client, sent):
    # Retry used to answer "nothing to write" after any result, and (when it did send) took
    # ``expected`` from the *current* text, which let a stale value overwrite a later edit.
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    await _accept(client, job_id, list_id)
    first = [p for k, p in sent if k == "ontime.write"][-1]
    await _deliver_result(
        utility["id"],
        job_id,
        list_id,
        first["request_id"],
        {"s1": "stale", "s2": "written", "s3": "written"},
    )

    # Song one still has the text the user previewed: it is retried, guarded by that text.
    sent.clear()
    res = await client.post(f"{_plan(job_id, list_id)}/retry-write")
    assert res.status_code == 200, res.text
    retry = next(p for k, p in sent if k == "ontime.write")
    assert [w["event_id"] for w in retry["writes"]] == ["s1"]
    assert retry["writes"][0]["expected"] == "Fiol"


async def test_retry_never_overwrites_a_song_edited_in_ontime_since_the_preview(client, sent):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    await _accept(client, job_id, list_id)
    first = [p for k, p in sent if k == "ontime.write"][-1]
    await _deliver_result(
        utility["id"],
        job_id,
        list_id,
        first["request_id"],
        {"s1": "stale", "s2": "written", "s3": "written"},
    )
    # someone edited song one in Ontime; Link's next poll delivers the new text
    edited = [
        _event("s1", "One", solist="Anna, Bo", ljud="Fiol, Cello"),
        _event("s2", "Two", solist="Bo & Cia", ljud=_written(first, "s2")),
        _event("s3", "Three", solist="Dan", ljud=_written(first, "s3")),
    ]
    await _ingest(utility["id"], job_id, list_id, events=edited, revision=9)
    sent.clear()
    res = await client.post(f"{_plan(job_id, list_id)}/retry-write")
    assert res.status_code == 409  # the edit is not overwritten
    assert not [p for k, p in sent if k == "ontime.write"]


def _written(write, event_id):
    return next(w["value"] for w in write["writes"] if w["event_id"] == event_id)


async def test_changing_the_config_on_the_same_utility_asks_for_the_rundown_again(client, sent):
    # Link resends only when the rundown revision moves; clearing the plan alone left it empty.
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    sent.clear()
    await _configure(client, job_id, list_id, utility["id"], solist_field="Vokal")
    fetches = [p for k, p in sent if k == "ontime.fetch"]
    assert len(fetches) == 1 and fetches[0]["list_id"] == list_id
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["last_fetch"]["pending"] is True

    # a change that does not invalidate the parse (hiding a name) does not refetch
    sent.clear()
    await _configure(client, job_id, list_id, utility["id"], solist_field="Vokal", ignored=["x"])
    assert not [p for k, p in sent if k == "ontime.fetch"]


async def test_accept_is_refused_when_another_channel_was_unticked_after_the_preview(client):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=3)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    assert proposal and proposal["feasible"]
    # the proposal was built with three mics; one is unticked afterwards (no recompute happens)
    await _patch_attrs(client, job_id, {"id": ids[2]}, {"mic_plan_applicable": False})
    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 409
    for channel_id in ids:
        assert not (await _device(client, job_id, channel_id))["attributes"].get("mic_plan_names")


async def test_accept_is_refused_when_a_name_was_typed_on_a_channel_the_plan_does_not_change(
    client,
):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=2)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    # channel three is outside the pool and unchanged by the proposal; a hand-typed name there is
    # a pin the plan never saw
    assert ids[2] not in {c["channel_id"] for c in proposal["channel_changes"]}
    await _patch_attrs(client, job_id, {"id": ids[2]}, {"performer_name": "Anna"})
    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 409


async def test_a_reply_for_a_rundown_the_user_switched_away_from_is_discarded(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"], rundown_id="r2")

    async with db_mod.SessionLocal() as db:
        late = _rundown_payload(job_id, list_id, SHOW)  # a reply for r1, already in flight
        assert await service.ingest_rundown(db, UUID(utility["id"]), late) is None
    assert (await client.get(_plan(job_id, list_id))).json()["snapshot"]["song_count"] == 0

    async with db_mod.SessionLocal() as db:
        right = _rundown_payload(job_id, list_id, SHOW)
        right["rundown_id"] = "r2"
        right["rundown"]["id"] = "r2"
        assert await service.ingest_rundown(db, UUID(utility["id"]), right) is not None
    assert (await client.get(_plan(job_id, list_id))).json()["snapshot"]["song_count"] == 3


async def test_a_missing_rundown_still_fills_the_picker_with_ontimes_real_list(client):
    """Regression: a saved rundown id Ontime no longer has made the fetch fail with a bare error,
    so the rundown picker (fed from the snapshot) stayed empty and the user was stuck."""
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)  # a good read first: songs must survive
    failed = {
        "job_id": job_id,
        "list_id": list_id,
        "ok": False,
        "code": "rundown_missing",
        "error": "Rundown gone is not in Ontime",
        "rundown_id": "gone",
        "rundowns": [{"id": "e649a8", "title": "Default"}, {"id": "", "title": "no id"}, "junk"],
    }
    async with db_mod.SessionLocal() as db:
        assert await service.ingest_rundown(db, UUID(utility["id"]), failed) is not None
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["last_fetch"]["ok"] is False and state["last_fetch"]["code"] == "rundown_missing"
    # the picker's options: only well-formed entries, and the earlier songs are kept
    assert state["snapshot"]["rundowns"] == [{"id": "e649a8", "title": "Default"}]
    assert state["snapshot"]["song_count"] == 3


async def test_a_plain_fetch_error_keeps_the_existing_picker_list(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    before = (await client.get(_plan(job_id, list_id))).json()["snapshot"]["rundowns"]
    outage = {"job_id": job_id, "list_id": list_id, "ok": False, "error": "Ontime unreachable"}
    async with db_mod.SessionLocal() as db:
        await service.ingest_rundown(db, UUID(utility["id"]), outage)
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["snapshot"]["rundowns"] == before and "code" not in state["last_fetch"]


async def test_a_missing_write_field_is_reported_not_silent(client):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"], write_field="Nowhere")
    await _ingest(utility["id"], job_id, list_id)
    state = (await client.get(_plan(job_id, list_id))).json()
    assert "Nowhere" in state["snapshot"]["missing_fields"]
    proposal = state["proposal"]
    assert proposal["ontime_writes"] == []  # names still go to channels, but no Ontime write


async def test_a_deleted_role_channel_never_leaks_its_id_into_the_ontime_text(client):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=2)
    piano = ids[2]
    await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        roles=[{"field": "Pianist", "channel_id": piano}],
    )
    revision = (await _device(client, job_id, piano))["revision"]
    res = await client.delete(
        f"{BASE}/jobs/{job_id}/graph/devices/{piano}", params={"expected_revision": revision}
    )
    assert res.status_code == 204
    events = [_event("s1", "One", solist="Cissi", pianist="Cissi")]
    await _ingest(utility["id"], job_id, list_id, events=events)
    proposal = await _proposal(client, job_id, list_id)
    text = json.dumps(proposal["ontime_writes"])
    assert piano not in text  # no raw channel id in what would be written to Ontime
    assert "Cissi:Mic" in text  # she is just a normal shared-mic singer now


async def test_the_plan_relabels_and_announces_the_stage_plot_performers(client, monkeypatch, sent):
    job_id, list_id, ids, utility = await _setup(client, mics=2, tick=2)
    # a performer on the stage plot linked to the first channel
    res = await client.post(
        f"{BASE}/jobs/{job_id}/graph/devices",
        json={
            "domain": "other",
            "kind": "plot_element",
            "name": "Old name",
            "attributes": {
                "element_type": "performer",
                "label": "Old name",
                "linked_channel_id": ids[0],
            },
        },
    )
    assert res.status_code == 201, res.text
    element_id = res.json()["id"]
    # a second performer on the same mic, tied to a person in the mic plan: it keeps the name
    # typed on the plot (a shared mic would otherwise make it "Anna, Bo")
    res = await client.post(
        f"{BASE}/jobs/{job_id}/graph/devices",
        json={
            "domain": "other",
            "kind": "plot_element",
            "name": "Anna (lead)",
            "attributes": {
                "element_type": "performer",
                "label": "Anna (lead)",
                "linked_channel_id": ids[1],
                "micplan_person": {"list_id": list_id, "key": "anna", "name": "Anna"},
            },
        },
    )
    assert res.status_code == 201, res.text
    tied_id = res.json()["id"]

    events: list[tuple[str, dict]] = []

    async def capture(jid, kind, payload):
        events.append((kind, payload))

    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id, events=[_event("s1", "One", solist="Anna, Bo")])
    monkeypatch.setattr("app.domains.micplan.service.publish_job_event", capture)
    await _accept(client, job_id, list_id)

    element = await _device(client, job_id, element_id)
    # one singer per mic (which mic is the solver's choice): the plain performer follows its mic
    assert element["attributes"]["label"] in {"Anna", "Bo"}
    published = {p.get("id") for k, p in events if k == "graph.device.upsert"}
    assert element_id in published  # other clients are told the plot label changed
    # the other mic got a name too, but the tied performer is left alone
    other_mic = (await _device(client, job_id, ids[1]))["attributes"]
    assert other_mic.get("performer_name") in {"Anna", "Bo"}
    tied = await _device(client, job_id, tied_id)
    assert tied["attributes"]["label"] == "Anna (lead)"


async def test_every_mutation_publishes_an_ids_only_micplan_event(client, monkeypatch, sent):
    # The job room also reaches read-only crew sockets, so the realtime event must carry ids
    # only: the plan (singers, mics, songs) is served by the authenticated GET, never broadcast.
    events: list[tuple[str, dict]] = []

    async def capture(job_id, kind, payload):
        events.append((kind, payload))

    monkeypatch.setattr("app.domains.micplan.service.publish_job_event", capture)
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/suggest")
    proposal = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})

    micplan_events = [payload for kind, payload in events if kind == "micplan.upsert"]
    assert len(micplan_events) >= 3  # config, suggest, accept all announce themselves
    for payload in micplan_events:
        assert set(payload) == {"list_id", "updated_at"}
        assert payload["list_id"] == list_id


# --- live names ----------------------------------------------------------------------------


async def _accepted(client, sent, **configure):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"], **configure)
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 200, res.text
    return job_id, list_id, utility, res.json()


async def test_accepting_sends_link_the_per_song_live_names_table(client, sent):
    job_id, list_id, utility, state = await _accepted(client, sent)
    live = [p for k, p in sent if k == "ontime.live"][-1]
    assert live["enabled"] is True and live["list_id"] == list_id
    # Anna, Bo, Cia, Dan: every song of the show has exactly its singers named on channel numbers
    by_song = {s: {e["name"] for e in entries} for s, entries in live["songs"].items()}
    assert by_song == {"s1": {"Anna", "Bo"}, "s2": {"Bo", "Cia"}, "s3": {"Dan"}}
    numbers = {e["channel_number"] for entries in live["songs"].values() for e in entries}
    assert numbers <= {1, 2}
    # the table is the *accepted* plan: it matches what the channels now say
    on_channel = {c["number"]: c["plan_names"] for c in state["channels"]}
    for entries in live["songs"].values():
        for entry in entries:
            assert entry["name"] in on_channel[entry["channel_number"]]


async def test_a_pending_suggestion_never_renames_a_strip(client, sent):
    job_id, list_id, _, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    assert await _proposal(client, job_id, list_id)  # a proposal exists, nothing accepted
    async with db_mod.SessionLocal() as db:
        (payload,) = await service.live_payloads(db, UUID(utility["id"]))
    assert payload["enabled"] is False and payload["songs"] == {}


async def test_live_names_can_be_switched_off_per_list(client, sent):
    job_id, list_id, utility, _ = await _accepted(client, sent)
    await _configure(client, job_id, list_id, utility["id"], live_names=False)
    live = [p for k, p in sent if k == "ontime.live"][-1]
    # the plan is still accepted and the table still says who is on which mic (presets and learning
    # need it); only the renaming is off, which Link is told with ``names``
    assert live["enabled"] is True and live["names"] is False and "s1" in live["songs"]
    assert (await client.get(_plan(job_id, list_id))).json()["config"]["live_names"] is False


class _GreetingSocket:
    """A utility socket that takes its greeting and then disconnects, collecting what it was sent.

    The handler is driven directly instead of through Starlette's TestClient: a client that connects
    and closes without sending anything makes TestClient's shutdown wait forever on Python 3.15 (a
    CI hang, see tests/test_sync_ws_greeting.py), which says nothing about the app itself.
    """

    def __init__(self, token: str) -> None:
        self.query_params = {"token": token}
        self.messages: list[dict] = []

    async def accept(self) -> None:
        return None

    async def close(self, code: int = 1000) -> None:
        return None

    async def send_text(self, text: str) -> None:
        self.messages.append(json.loads(text))

    async def receive_text(self) -> str:
        raise WebSocketDisconnect()


class _ScriptedSocket(_GreetingSocket):
    """A utility socket that takes its greeting, then sends a script of messages and disconnects.

    A script entry is a message, or a function of the messages received so far that returns one (for
    an answer that depends on what the API asked). The function may also be a coroutine, so it can
    drive the REST API on the test's own loop before handing back the next socket message. Like
    ``_GreetingSocket`` it drives the handler to completion on the test's own loop instead of
    through TestClient, whose second event loop can hang at teardown on Python 3.15 and can leave
    SQLite locked for the next test (a CI flake).
    """

    def __init__(self, token: str, script: list) -> None:
        super().__init__(token)
        self.script = list(script)

    async def receive_text(self) -> str:
        if not self.script:
            raise WebSocketDisconnect()
        item = self.script.pop(0)
        value = item(self.messages) if callable(item) else item
        # An async step runs on this same loop, so the REST call and the socket handler never
        # straddle two event loops (which is what cancels aiosqlite rollbacks on teardown).
        if asyncio.iscoroutine(value):
            value = await value
        return json.dumps(value)

    def of_type(self, kind: str) -> list[dict]:
        return [m for m in self.messages if m["type"] == kind]


async def _run_socket(socket: _GreetingSocket) -> None:
    """Run the utility handler on the test's own loop, with no TestClient portal involved."""
    async with db_mod.SessionLocal() as db:
        await sync_utility_ws(socket, db)  # type: ignore[arg-type]
    # Yield once so anything the handler scheduled on this loop settles before the next test
    # reuses the shared SQLite database.
    await asyncio.sleep(0)


async def test_the_tab_lists_who_hands_each_mic_to_whom(client, sent):
    job_id, list_id, utility, state = await _accepted(client, sent)
    found = state["handovers"]
    # Which mic the solver reuses is its choice; what matters is each handover is between two
    # different people on one mic, in running order, and Anna gives hers to Cia in song two.
    assert found and [h["event_id"] for h in found] == ["s2", "s3"][: len(found)]
    assert all(h["from"] and h["to"] and h["from"] != h["to"] for h in found)
    assert ("Anna", "Cia") in {(h["from"], h["to"]) for h in found if h["event_id"] == "s2"}
    assert all(h["channel_id"] and h["label"].startswith("Mic ") for h in found)
    # a plan nobody accepted has no handovers (a suggestion is nobody's mic)
    fresh_job, fresh_list, _ids, fresh_utility = await _setup(client)
    await _configure(client, fresh_job, fresh_list, fresh_utility["id"])
    await _ingest(fresh_utility["id"], fresh_job, fresh_list)
    assert (await client.get(_plan(fresh_job, fresh_list))).json()["handovers"] == []


async def test_link_gets_the_live_table_when_it_connects(client, sent):
    job_id, list_id, utility, _ = await _accepted(client, sent)
    socket = _GreetingSocket(utility["token"])
    await _run_socket(socket)
    live = next((m for m in socket.messages if m["type"] == "ontime.live"), None)
    assert live is not None and live["utility_only"] is True
    assert live["payload"]["enabled"] is True and "s1" in live["payload"]["songs"]


async def test_link_reports_the_running_song_for_the_tab(client, sent):
    job_id, list_id, utility, _ = await _accepted(client, sent)
    now = {"job_id": job_id, "list_id": list_id, "event_id": "s2"}
    async with db_mod.SessionLocal() as db:
        row = await service.ingest_now(db, UUID(utility["id"]), now)
    assert row is not None
    live = (await client.get(_plan(job_id, list_id))).json()["live"]
    assert live["event_id"] == "s2" and live["title"] == "Two" and live["in_plan"] is True
    # who is on each mic right now, exactly what Link puts on the console (Bo and Cia sing song 2)
    assert sorted(m["name"] for m in live["mics"]) == ["Bo", "Cia"]
    assert all(m["label"].startswith("Mic ") and m["channel_id"] for m in live["mics"])
    # the same song again changes nothing (no republish storm from a 1 s poll)
    async with db_mod.SessionLocal() as db:
        assert await service.ingest_now(db, UUID(utility["id"]), now) is None
    # a stopped show clears it; a song that is not in the rundown is reported as such
    async with db_mod.SessionLocal() as db:
        await service.ingest_now(db, UUID(utility["id"]), {**now, "event_id": None})
    stopped = (await client.get(_plan(job_id, list_id))).json()["live"]
    assert stopped["event_id"] is None and stopped["mics"] == []
    async with db_mod.SessionLocal() as db:
        await service.ingest_now(db, UUID(utility["id"]), {**now, "event_id": "zzz"})
    assert (await client.get(_plan(job_id, list_id))).json()["live"]["in_plan"] is False


async def test_a_utility_cannot_report_the_running_song_of_a_plan_it_is_not_bound_to(client, sent):
    job_id, list_id, utility, _ = await _accepted(client, sent)
    other = (await client.post(f"{BASE}/sync/utilities", json={"name": "Other"})).json()
    async with db_mod.SessionLocal() as db:
        assert (
            await service.ingest_now(
                db, UUID(other["id"]), {"job_id": job_id, "list_id": list_id, "event_id": "s1"}
            )
            is None
        )


async def test_a_utility_is_outdated_until_its_hello_reports_the_latest_protocol(client):
    from app.domains.sync import service as sync_service
    from app.domains.sync.models import SyncUtility
    from app.domains.sync.schemas import LATEST_LINK_PROTOCOL

    utility = (await client.post(f"{BASE}/sync/utilities", json={"name": "Venue Link"})).json()
    assert utility["outdated"] is False  # never connected: unknown, not outdated

    async def hello(capabilities):
        async with db_mod.SessionLocal() as db:
            row = await db.get(SyncUtility, UUID(utility["id"]))
            await sync_service.record_hello(db, row, {"capabilities": capabilities})
        listed = (await client.get(f"{BASE}/sync/utilities")).json()
        return next(u for u in listed if u["id"] == utility["id"])["outdated"]

    assert await hello({"write": ["name"], "ontime": True}) is True  # an older build: no protocol
    assert await hello({"protocol": LATEST_LINK_PROTOCOL - 1}) is True
    assert await hello({"protocol": LATEST_LINK_PROTOCOL}) is False


# --- crew link: next mic switch ------------------------------------------------------------


async def _share_token(client, job_id):
    res = await client.post(f"{BASE}/jobs/{job_id}/share")
    assert res.status_code == 200, res.text
    return res.json()["token"]


async def test_the_crew_link_gets_only_the_running_and_next_songs_mic_changes(client, sent):
    job_id, list_id, utility, _ = await _accepted(client, sent)
    token = await _share_token(client, job_id)
    async with db_mod.SessionLocal() as db:
        await service.ingest_now(
            db, UUID(utility["id"]), {"job_id": job_id, "list_id": list_id, "event_id": "s1"}
        )
    # a crew member has only the token: a fresh client with no login
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as crew:
        res = await crew.get(f"{BASE}/jobs/{job_id}/mic-switch", params={"token": token})
    assert res.status_code == 200, res.text
    (entry,) = res.json()["lists"]
    assert entry["now"]["title"] == "One" and entry["next"]["title"] == "Two"
    # Anna's mic passes to Cia in song two; Bo keeps his
    assert [(c["from"], c["to"]) for c in entry["changes"]] == [("Anna", "Cia")]
    # nothing beyond the running and next song leaves the server (Dan only sings song three)
    assert "Dan" not in res.text and "Three" not in res.text


async def test_the_crew_mic_switch_needs_a_share_token_for_that_job(client, sent):
    job_id, list_id, utility, _ = await _accepted(client, sent)
    other_job = (await client.post(f"{BASE}/jobs", json={"title": "Other"})).json()["id"]
    wrong = await _share_token(client, other_job)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as crew:
        assert (await crew.get(f"{BASE}/jobs/{job_id}/mic-switch")).status_code == 422
        for token in ("garbage", wrong):
            res = await crew.get(f"{BASE}/jobs/{job_id}/mic-switch", params={"token": token})
            assert res.status_code == 401


# --- crew link: the whole accepted plan (read-only Mic plan tab) ---------------------------


async def _crew_plan(job_id, token):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as crew:
        return await crew.get(f"{BASE}/jobs/{job_id}/mic-plan", params={"token": token})


async def test_the_crew_link_gets_the_whole_accepted_plan_song_by_song(client, sent):
    job_id, list_id, utility, _ = await _accepted(client, sent)
    token = await _share_token(client, job_id)
    res = await _crew_plan(job_id, token)
    assert res.status_code == 200, res.text
    (entry,) = res.json()["lists"]
    assert entry["list_id"] == list_id
    # every song, in running order, with who is on which mic (unlike /mic-switch: not just now+next)
    assert [s["title"] for s in entry["songs"]] == ["One", "Two", "Three"]
    by_song = {s["title"]: {m["label"]: m["name"] for m in s["mics"]} for s in entry["songs"]}
    assert sorted(by_song["One"].values()) == ["Anna", "Bo"]
    assert sorted(by_song["Two"].values()) == ["Bo", "Cia"]
    assert list(by_song["Three"].values()) == ["Dan"]
    # the mics that carry someone, numbered, for the by-mic view
    assert [m["number"] for m in entry["mics"]] == sorted(m["number"] for m in entry["mics"])
    used = {m["number"] for s in entry["songs"] for m in s["mics"]}
    assert {m["number"] for m in entry["mics"]} == used
    # what must never reach the crew: presets, the bound utility, Ontime details
    for secret in ("preset", "utility", "token", "rundown_id", "baseline"):
        assert secret not in res.text.lower()


async def test_the_crew_plan_is_only_the_accepted_plan_and_needs_a_token_for_that_job(client, sent):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    token = await _share_token(client, job_id)
    assert (await _crew_plan(job_id, token)).json()["lists"] == []  # a suggestion is nobody's mic
    proposal = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})
    assert len((await _crew_plan(job_id, token)).json()["lists"]) == 1
    # still shown with console renaming switched off: it is the plan, not Link's table
    await _configure(client, job_id, list_id, utility["id"], live_names=False)
    assert len((await _crew_plan(job_id, token)).json()["lists"]) == 1

    other_job = (await client.post(f"{BASE}/jobs", json={"title": "Other"})).json()["id"]
    wrong = await _share_token(client, other_job)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as crew:
        assert (await crew.get(f"{BASE}/jobs/{job_id}/mic-plan")).status_code == 422
        for bad in ("garbage", wrong):
            res = await crew.get(f"{BASE}/jobs/{job_id}/mic-plan", params={"token": bad})
            assert res.status_code == 401


async def test_the_crew_mic_switch_needs_an_accepted_plan_but_not_console_renaming(client, sent):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    token = await _share_token(client, job_id)

    async def lists():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as crew:
            res = await crew.get(f"{BASE}/jobs/{job_id}/mic-switch", params={"token": token})
            return res.json()["lists"]

    assert await lists() == []  # a suggestion nobody accepted is not shown to crew
    proposal = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})
    assert len(await lists()) == 1
    # Regression: turning off console renaming used to hide the crew card as well, although the
    # plan (and the Mikbyten field) stay active. Only Link's console table is switched off.
    await _configure(client, job_id, list_id, utility["id"], live_names=False)
    assert len(await lists()) == 1
    async with db_mod.SessionLocal() as db:
        (table,) = await service.live_payloads(db, UUID(utility["id"]))
    assert table["enabled"] is True and table["names"] is False and "s1" in table["songs"]


# --- the mic-changes field (Mikbyten) ------------------------------------------------------

WITH_CHANGES = {**CUSTOM_FIELDS, "Mikbyten": {"type": "text", "label": "Mikbyten"}}


async def _hello(utility_id, protocol):
    from app.domains.sync import service as sync_service
    from app.domains.sync.models import SyncUtility

    async with db_mod.SessionLocal() as db:
        row = await db.get(SyncUtility, UUID(utility_id))
        caps = {"ontime": True, **({"protocol": protocol} if protocol else {})}
        await sync_service.record_hello(db, row, {"capabilities": caps})


async def _plan_with_changes(client, sent, *, protocol, events=SHOW, fields=WITH_CHANGES):
    job_id, list_id, ids, utility = await _setup(client)
    await _hello(utility["id"], protocol)
    await _configure(client, job_id, list_id, utility["id"])
    async with db_mod.SessionLocal() as db:
        await service.ingest_rundown(
            db,
            UUID(utility["id"]),
            _rundown_payload(job_id, list_id, events, custom_fields=fields),
        )
    return job_id, list_id, utility


async def test_the_proposal_writes_changes_versus_the_previous_song_to_their_own_field(
    client, sent
):
    import re

    job_id, list_id, utility = await _plan_with_changes(client, sent, protocol=3)
    proposal = await _proposal(client, job_id, list_id)
    by_key: dict[str, dict] = {}
    for w in proposal["ontime_writes"]:
        by_key.setdefault(w["key"], {})[w["event_id"]] = w
    # Ljud keeps the full lineup (unchanged behaviour) and Mikbyten gets only the changes
    assert set(by_key) == {"Ljud", "Mikbyten"}
    assert by_key["Ljud"]["s1"]["value"].startswith("Fiol [Mic: ")
    first = by_key["Mikbyten"]["s1"]["value"]
    assert "→" not in first and "Anna" in first and "Bo" in first  # first song: all new
    assert re.fullmatch(r"Mic \d: Anna → Cia", by_key["Mikbyten"]["s2"]["value"])  # Bo keeps his
    third = by_key["Mikbyten"]["s3"]["value"]
    assert "Dan" in third and "→" in third
    # the review shows what each song's changes field will say
    song_one = next(s for s in proposal["songs"] if s["event_id"] == "s1")
    assert song_one["changes_after"] == first


async def test_people_on_their_own_mic_are_active_but_never_listed_as_mic_changes(client, sent):
    # Pelle has a mic of his own (a hand-typed name on channel 3, a pin). He is an active mic in his
    # songs everywhere, but nobody has to hand him a mic, so he is left out of the change lists.
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=3)
    await _patch_attrs(client, job_id, {"id": ids[2]}, {"performer_name": "Pelle"})
    await _hello(utility["id"], 3)
    await _configure(client, job_id, list_id, utility["id"])
    events = [
        _event("s1", "One", solist="Anna, Pelle"),
        _event("s2", "Two", solist="Bo"),
        _event("s3", "Three", solist="Pelle, Bo"),
    ]
    async with db_mod.SessionLocal() as db:
        await service.ingest_rundown(
            db,
            UUID(utility["id"]),
            _rundown_payload(job_id, list_id, events, custom_fields=WITH_CHANGES),
        )
    proposal = await _proposal(client, job_id, list_id)
    writes = {(w["event_id"], w["key"]): w["value"] for w in proposal["ontime_writes"]}
    # Mikbyten (the changes field) never mentions him; Ljud (the full lineup) still does
    assert not any("Pelle" in v for (_e, k), v in writes.items() if k == "Mikbyten")
    assert "Pelle:Mic 3" in writes[("s1", "Ljud")] and "Pelle" in writes[("s3", "Ljud")]
    assert "Anna" in writes[("s1", "Mikbyten")]  # a shared mic is still a change
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})

    # Link's table is unchanged by this: his mic is still named for his songs
    async with db_mod.SessionLocal() as db:
        (live,) = await service.live_payloads(db, UUID(utility["id"]))
    assert [e["name"] for e in live["songs"]["s3"] if e["channel_number"] == 3] == ["Pelle"]

    # the crew card for song two -> three: nothing hands Pelle a mic, he has his own
    async with db_mod.SessionLocal() as db:
        await service.ingest_now(
            db, UUID(utility["id"]), {"job_id": job_id, "list_id": list_id, "event_id": "s2"}
        )
    token = await _share_token(client, job_id)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as crew:
        switch = (
            await crew.get(f"{BASE}/jobs/{job_id}/mic-switch", params={"token": token})
        ).json()
    (entry,) = switch["lists"]
    assert entry["next"]["title"] == "Three"
    assert all(c["to"] != "Pelle" for c in entry["changes"])
    # ...but the crew's Mic plan still shows him on his mic in his songs
    plan = (await _crew_plan(job_id, token)).json()["lists"][0]
    song_three = next(s for s in plan["songs"] if s["event_id"] == "s3")
    assert "Pelle" in [m["name"] for m in song_three["mics"]]

    # The one mic-change rule holds in every other view too. Overview: his cells are flagged own
    # (so the matrix never highlights them), the shared mic's are not.
    state = (await client.get(_plan(job_id, list_id))).json()
    cells = [c for s in state["overview"]["songs"] for c in s["cells"]]
    assert {c["own"] for c in cells if c["name"] == "Pelle"} == {True}
    assert {c["own"] for c in cells if c["name"] != "Pelle"} == {False}
    # Report: his mic is not "picked up before song" and not listed as "left free" in song two,
    # where it goes idle (regression: the idle check read the song's own set, which lacks idle
    # mics).
    from app.domains.reports.micplan_context import mic_plan_rows

    async with db_mod.SessionLocal() as db:
        rows = await mic_plan_rows(db, UUID(job_id))
    assert all(r["channel_number"] != 3 for r in rows["mic_changes"])
    assert any(r["channel_number"] != 3 for r in rows["mic_changes"])
    # Display widget: the Ontime block carries mic labels, so the own labels are passed in
    async with db_mod.SessionLocal() as db:
        row = await service.find_row(db, UUID(job_id), UUID(list_id))
        own_labels = service.own_mic_labels(
            row, await service.load_channels(db, row.job_id, row.list_id)
        )
    assert own_labels["s1"] == {"Mic 3"} and own_labels["s3"] == {"Mic 3"}


async def test_accept_sends_both_fields_to_a_current_link_and_matches_results_by_field(
    client, sent
):
    job_id, list_id, utility = await _plan_with_changes(client, sent, protocol=3)
    proposal = await _proposal(client, job_id, list_id)
    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 200, res.text
    write = next(p for k, p in sent if k == "ontime.write")
    assert {(w["event_id"], w["key"]) for w in write["writes"]} >= {
        ("s1", "Ljud"),
        ("s1", "Mikbyten"),
    }
    # Link answers per (song, field); both must be recorded, and the stored rundown follows so the
    # next suggestion does not propose the same writes again.
    results = [
        {"event_id": w["event_id"], "key": w["key"], "status": "written"} for w in write["writes"]
    ]
    async with db_mod.SessionLocal() as db:
        await service.ingest_write_result(
            db,
            UUID(utility["id"]),
            {
                "request_id": write["request_id"],
                "job_id": job_id,
                "list_id": list_id,
                "ok": True,
                "results": results,
            },
        )
    state = (await client.post(f"{_plan(job_id, list_id)}/suggest")).json()
    assert state["proposal"] is None
    assert {r["field"] for r in state["last_write"]["results"]} == {"main", "changes"}


async def test_an_old_link_never_receives_the_changes_field_so_it_cannot_land_in_ljud(client, sent):
    job_id, list_id, utility = await _plan_with_changes(client, sent, protocol=2)
    proposal = await _proposal(client, job_id, list_id)
    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 200, res.text
    write = next(p for k, p in sent if k == "ontime.write")
    # an old Link ignores per-write keys and would write everything into Ljud
    assert {w["key"] for w in write["writes"]} == {"Ljud"}
    assert res.json()["last_write"]["skipped_for_old_link"] == 3


async def test_a_link_that_never_reported_a_protocol_is_treated_as_old(client, sent):
    job_id, list_id, utility = await _plan_with_changes(client, sent, protocol=None)
    proposal = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})
    write = next(p for k, p in sent if k == "ontime.write")
    assert {w["key"] for w in write["writes"]} == {"Ljud"}


async def test_a_missing_changes_field_is_reported_and_only_ljud_is_written(client, sent):
    job_id, list_id, utility = await _plan_with_changes(
        client, sent, protocol=3, fields=CUSTOM_FIELDS
    )
    state = (await client.get(_plan(job_id, list_id))).json()
    assert "Mikbyten" in state["snapshot"]["missing_fields"]
    proposal = state["proposal"]
    assert {w["key"] for w in proposal["ontime_writes"]} == {"Ljud"}


async def test_the_changes_field_can_be_switched_off_by_clearing_its_name(client, sent):
    job_id, list_id, utility = await _plan_with_changes(client, sent, protocol=3)
    await _configure(client, job_id, list_id, utility["id"], changes_field="")
    async with db_mod.SessionLocal() as db:
        await service.ingest_rundown(
            db,
            UUID(utility["id"]),
            _rundown_payload(job_id, list_id, SHOW, custom_fields=WITH_CHANGES),
        )
    proposal = await _proposal(client, job_id, list_id)
    assert {w["key"] for w in proposal["ontime_writes"]} == {"Ljud"}
    assert (await client.get(_plan(job_id, list_id))).json()["config"]["changes_field"] == ""


# --- a Link that answers before the API has finished its request ---------------------------


@pytest.fixture
def instant_link(monkeypatch):
    """A Link so fast that its rundown arrives *while* the API is still handling the request.

    The API used to send ``ontime.fetch`` and only then record the fetch as pending, so a fast
    answer was overwritten by "pending" and the tab waited forever ("No answer yet"). This fake
    answers inside the send itself, which is the worst case of that ordering.
    """
    ids: dict[str, str] = {}

    async def answer(utility_id, message):
        if message["type"] in ("ontime.watch", "ontime.fetch") and ids:
            wants_rundown = message["type"] == "ontime.fetch" or message["payload"].get("watches")
            if wants_rundown:
                async with db_mod.SessionLocal() as db:
                    await service.ingest_rundown(
                        db,
                        UUID(str(utility_id)),
                        _rundown_payload(ids["job"], ids["list"], SHOW),
                    )

    monkeypatch.setattr("app.domains.micplan.router.publish_utility_event", answer)
    return ids


async def test_a_rundown_that_arrives_during_a_config_save_is_not_overwritten_by_pending(
    client, instant_link
):
    job_id, list_id, ids, utility = await _setup(client)
    instant_link.update(job=job_id, list=list_id)
    state = await _configure(client, job_id, list_id, utility["id"])
    assert state["last_fetch"].get("pending") is not True, state["last_fetch"]
    assert state["last_fetch"].get("ok") is True
    assert state["snapshot"]["song_count"] == 3


async def test_a_rundown_that_arrives_during_a_manual_fetch_is_not_overwritten_by_pending(
    client, instant_link
):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])  # before the fast Link exists
    instant_link.update(job=job_id, list=list_id)
    res = await client.post(f"{_plan(job_id, list_id)}/fetch")
    assert res.status_code == 202, res.text
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["last_fetch"].get("pending") is not True, state["last_fetch"]
    assert state["snapshot"]["song_count"] == 3


# --- review findings: acceptance, and the changes field's name ------------------------------


async def test_a_plan_made_only_of_pinned_singers_still_names_the_mics_live(client, sent):
    """Regression: "accepted" was tested as "has shared-mic assignments", so a show where every
    singer is pinned (typed on a channel) got ``enabled: false`` and no mic took a name."""
    job_id, list_id, ids, utility = await _setup(client, mics=4, tick=0)
    for channel_id, name in zip(ids, ("Anna", "Bo", "Cia", "Dan"), strict=True):
        await _patch_attrs(client, job_id, {"id": channel_id}, {"performer_name": name})
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    assert proposal is not None
    res = await client.post(
        f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]}
    )
    assert res.status_code == 200, res.text
    live = [p for k, p in sent if k == "ontime.live"][-1]
    assert live["enabled"] is True
    assert {e["name"] for e in live["songs"]["s1"]} == {"Anna", "Bo"}


async def test_a_declined_plan_is_not_an_accepted_one(client, sent):
    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    proposal = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/decline", json={"proposal_id": proposal["id"]})
    async with db_mod.SessionLocal() as db:
        (table,) = await service.live_payloads(db, UUID(utility["id"]))
    assert table["enabled"] is False


@pytest.mark.parametrize("name", ["Solist", "solist", "Ljud", "LJUD", "Pianist"])
async def test_the_changes_field_cannot_be_a_field_the_plan_reads_or_writes(client, name):
    job_id, list_id, ids, utility = await _setup(client)
    body = {
        "utility_id": utility["id"],
        "solist_field": "Solist",
        "write_field": "Ljud",
        "roles": [{"field": "Pianist", "channel_id": None}],
        "ignored": [],
        "changes_field": name,
    }
    res = await client.put(f"{_plan(job_id, list_id)}/config", json=body)
    assert res.status_code == 422, res.text
    assert "different field" in res.text
    # a distinct name is fine
    ok = await client.put(
        f"{_plan(job_id, list_id)}/config", json={**body, "changes_field": "Mikbyten"}
    )
    assert ok.status_code == 200, ok.text


def test_two_names_that_resolve_to_one_ontime_field_never_make_the_changes_field_a_duplicate():
    """Ontime matches by key or label, so 'Mikbyten' could be the label of the Ljud field."""
    config = {
        "solist_field": "Solist",
        "write_field": "Ljud",
        "changes_field": "Mikbyten",
        "roles": [],
    }
    fields = {"Ljud": {"label": "Mikbyten"}, "Solist": {"label": "Solist"}}
    keys, missing = service._resolve_keys(config, fields)
    assert keys["write"] == "Ljud" and keys["changes"] is None
    assert any("already used" in m for m in missing)


# --- person presets: capture, storage, push ------------------------------------------------

PRESETS_ON = {"enabled": True, "scope": 24, "reapply_same": False}
# What Link reads from the console: an opaque blob. The marker proves it never leaks into the read
# model (the tab only gets metadata) or onto any socket but the utility's own.
BLOB = {
    "data": {"eq": {"generic": {"bands.1.gain": 4.0, "marker": "SECRET-EQ-MARKER"}}},
    "scope": 24,
    "channel": {"offset": 0, "type": 0},
}


async def _presets_plan(client, *, presets=None, hello=True):
    job_id, list_id, ids, utility = await _setup(client)
    if hello:
        await _hello(utility["id"], 4)
    await _configure(client, job_id, list_id, utility["id"], presets=presets or PRESETS_ON)
    await _ingest(utility["id"], job_id, list_id)
    return job_id, list_id, ids, utility


async def _capture(client, job_id, list_id, **body):
    return await client.post(f"{_plan(job_id, list_id)}/presets/capture", json=body)


async def _answer(utility, job_id, list_id, request_id, **kw):
    """Play Link: reply to a ``preset.capture`` request."""
    payload = {
        "request_id": request_id,
        "job_id": job_id,
        "list_id": list_id,
        "ok": True,
        "blob": BLOB,
    }
    payload.update(kw)
    async with db_mod.SessionLocal() as db:
        return await service.ingest_captured(db, UUID(utility["id"]), payload)


def _requested(sent):
    return [p for k, p in sent if k == "preset.capture"][-1]


async def test_a_capture_asks_link_to_read_one_channel_and_writes_nothing(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    res = await _capture(client, job_id, list_id, kind="person", key="Anna", channel_id=ids[0])
    assert res.status_code == 202, res.text
    request = _requested(sent)
    # the person key is normalised, the console channel is the mic's number, the scope the list's
    assert (request["kind"], request["key"], request["channel_number"], request["scope"]) == (
        "person",
        "anna",
        1,
        24,
    )
    assert res.json()["presets"]["pending"]["key"] == "anna"
    assert not [k for k, _ in sent if k == "ontime.write"]  # reading the console, nothing else


async def test_the_captured_blob_is_stored_for_link_but_never_shown_to_the_tab(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="person", key="anna", channel_id=ids[0])
    row = await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    assert row is not None
    state = (await client.get(_plan(job_id, list_id))).json()
    assert "SECRET-EQ-MARKER" not in json.dumps(state)  # metadata only in the read model
    meta = state["presets"]["people"]["anna"]
    assert meta["stale"] is False and meta["bytes"] > 0 and meta["source"] == "Mic 1"
    assert state["presets"]["pending"] is None
    assert state["presets"]["last_capture"]["ok"] is True
    # ...but it is what Link is sent, so it can apply it without the internet
    async with db_mod.SessionLocal() as db:
        (table,) = await service.presets_payloads(db, UUID(utility["id"]))
    assert table["people"]["anna"] == BLOB and table["scope"] == 24


async def test_a_baseline_is_stored_per_mic_and_sent_under_its_channel_number(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[1])
    request = _requested(sent)
    assert request["kind"] == "baseline" and request["channel_number"] == 2
    await _answer(utility, job_id, list_id, request["request_id"])
    state = (await client.get(_plan(job_id, list_id))).json()
    assert ids[1] in state["presets"]["baselines"]
    async with db_mod.SessionLocal() as db:
        (table,) = await service.presets_payloads(db, UUID(utility["id"]))
    assert table["baselines"] == {"2": BLOB}


async def test_a_failed_or_malformed_capture_is_reported_and_stores_nothing(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="person", key="anna", channel_id=ids[0])
    await _answer(
        utility, job_id, list_id, _requested(sent)["request_id"], ok=False, error="console is off"
    )
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["presets"]["last_capture"] == {
        **state["presets"]["last_capture"],
        "ok": False,
        "error": "console is off",
    }
    assert state["presets"]["people"] == {} and state["presets"]["pending"] is None

    await _capture(client, job_id, list_id, kind="person", key="anna", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"], blob={"nonsense": 1})
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["presets"]["last_capture"]["ok"] is False and state["presets"]["people"] == {}


async def test_capture_requests_are_validated(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    unknown = await _capture(
        client, job_id, list_id, kind="person", key="Nobody", channel_id=ids[0]
    )
    assert unknown.status_code == 422
    elsewhere = await _capture(
        client,
        job_id,
        list_id,
        kind="person",
        key="anna",
        channel_id="00000000-0000-0000-0000-000000000001",
    )
    assert elsewhere.status_code == 404
    assert (
        await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[0])
    ).status_code == 202
    # one capture at a time: a second request while the first is unanswered is refused
    busy = await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[1])
    assert busy.status_code == 409


async def test_a_capture_needs_a_link_utility(client, sent):
    job_id, list_id, ids, utility = await _setup(client)
    res = await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[0])
    assert res.status_code == 409


async def test_only_the_plans_own_utility_can_answer_a_capture(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[0])
    request_id = _requested(sent)["request_id"]
    other = (await client.post(f"{BASE}/sync/utilities", json={"name": "Other"})).json()
    assert await _answer(other, job_id, list_id, request_id) is None  # not bound to this plan
    assert await _answer(utility, job_id, list_id, "an-old-request") is None  # not waited for
    assert (await client.get(_plan(job_id, list_id))).json()["presets"]["pending"] is not None


async def test_presets_captured_under_another_scope_are_withheld_until_captured_again(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="person", key="anna", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    # the list now allows EQ only: Anna's EQ+Dyn blob would not match the baseline's scope
    await _configure(
        client, job_id, list_id, utility["id"], presets={**PRESETS_ON, "scope": 1 << 4}
    )
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["presets"]["people"]["anna"]["stale"] is True
    live = [p for k, p in sent if k == "ontime.presets"][-1]
    assert live["people"] == {} and live["scope"] == 16  # withheld from Link
    await _configure(client, job_id, list_id, utility["id"], presets=PRESETS_ON)
    assert "anna" in [p for k, p in sent if k == "ontime.presets"][-1]["people"]


async def test_presets_are_only_enabled_for_an_accepted_plan_and_when_switched_on(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    async with db_mod.SessionLocal() as db:
        (before,) = await service.presets_payloads(db, UUID(utility["id"]))
    assert before["enabled"] is False  # switched on, but nothing accepted yet
    proposal = await _proposal(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/accept", json={"proposal_id": proposal["id"]})
    assert [p for k, p in sent if k == "ontime.presets"][-1]["enabled"] is True
    await _configure(
        client, job_id, list_id, utility["id"], presets={**PRESETS_ON, "enabled": False}
    )
    assert [p for k, p in sent if k == "ontime.presets"][-1]["enabled"] is False


async def test_presets_are_off_by_default(client, sent):
    job_id, list_id, ids, utility = await _setup(client)
    state = await _configure(client, job_id, list_id, utility["id"])
    assert state["config"]["presets"] == {
        "enabled": False,
        "scope": 24,
        "reapply_same": False,
        "common_channel_ids": None,  # the common baseline covers every mic until selected
        "learn": False,  # learning from the show is opt-in
        "fade_enabled": False,
        "fade_ms": 400,
        "fade_sections": ["eq"],
    }


async def test_a_preset_and_a_baseline_can_be_deleted(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    for body in (
        {"kind": "person", "key": "anna", "channel_id": ids[0]},
        {"kind": "baseline", "channel_id": ids[1]},
    ):
        await _capture(client, job_id, list_id, **body)
        await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    base = _plan(job_id, list_id)
    assert (await client.delete(f"{base}/presets/people/anna")).status_code == 200
    assert (await client.delete(f"{base}/presets/people/anna")).status_code == 404
    assert (await client.delete(f"{base}/presets/baselines/{ids[1]}")).status_code == 200
    assert (await client.delete(f"{base}/presets/baselines/{ids[1]}")).status_code == 404
    last = [p for k, p in sent if k == "ontime.presets"][-1]
    assert last["people"] == {} and last["baselines"] == {}  # Link is told to forget them


async def test_link_gets_the_preset_tables_when_it_connects_and_after_a_capture(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[0])
    request_id = _requested(sent)["request_id"]
    # Link answers the pending capture over the socket; it gets the new table straight back
    answer = {
        "type": "preset.captured",
        "payload": {
            "request_id": request_id,
            "job_id": job_id,
            "list_id": list_id,
            "ok": True,
            "blob": BLOB,
        },
    }
    socket = _ScriptedSocket(utility["token"], [answer])
    await _run_socket(socket)
    tables = socket.of_type("ontime.presets")
    assert tables[0]["utility_only"] is True
    assert tables[0]["payload"]["baselines"] == {}  # nothing captured yet
    assert tables[-1]["payload"]["baselines"] == {"1": BLOB}


async def test_live_entries_carry_the_person_keys_so_link_can_look_a_preset_up(client, sent):
    job_id, list_id, utility, _ = await _accepted(client, sent)
    live = [p for k, p in sent if k == "ontime.live"][-1]
    people = {tuple(e["persons"]) for entries in live["songs"].values() for e in entries}
    assert people == {("anna",), ("bo",), ("cia",), ("dan",)}


# --- one common baseline for all (or some) mics --------------------------------------------


async def test_a_common_baseline_is_captured_once_and_sent_as_one_blob_for_all_mics(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="common", channel_id=ids[0])
    request = _requested(sent)
    assert request["kind"] == "common" and request["channel_number"] == 1  # the reference mic
    await _answer(utility, job_id, list_id, request["request_id"])
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["presets"]["common"]["stale"] is False
    assert "SECRET-EQ-MARKER" not in json.dumps(state)
    async with db_mod.SessionLocal() as db:
        (table,) = await service.presets_payloads(db, UUID(utility["id"]))
    # one blob (not one copy per channel); ``numbers: None`` means every mic in the plan
    assert table["common"] == {"blob": BLOB, "numbers": None}
    assert table["baselines"] == {}


async def test_the_common_baseline_can_be_limited_to_a_selection_of_mics(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="common", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        presets={**PRESETS_ON, "common_channel_ids": [ids[1], ids[0]]},
    )
    assert [p for k, p in sent if k == "ontime.presets"][-1]["common"]["numbers"] == [1, 2]
    await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        presets={**PRESETS_ON, "common_channel_ids": [ids[1]]},
    )
    assert [p for k, p in sent if k == "ontime.presets"][-1]["common"]["numbers"] == [2]


async def test_a_selection_must_name_channels_of_this_list(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    body = {
        "utility_id": utility["id"],
        "solist_field": "Solist",
        "write_field": "Ljud",
        "roles": [],
        "ignored": [],
        "presets": {**PRESETS_ON, "common_channel_ids": ["00000000-0000-0000-0000-000000000001"]},
    }
    res = await client.put(f"{_plan(job_id, list_id)}/config", json=body)
    assert res.status_code == 422 and "not in this list" in res.text


async def test_a_mics_own_baseline_is_sent_next_to_the_common_one_so_link_can_prefer_it(
    client, sent
):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="common", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    own = {**BLOB, "data": {"eq": {"generic": {"marker": "OWN"}}}}
    await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[1])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"], blob=own)
    async with db_mod.SessionLocal() as db:
        (table,) = await service.presets_payloads(db, UUID(utility["id"]))
    assert table["common"]["blob"] == BLOB and table["baselines"] == {"2": own}


async def test_a_common_baseline_under_another_scope_is_withheld_and_it_can_be_deleted(
    client, sent
):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="common", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    await _configure(client, job_id, list_id, utility["id"], presets={**PRESETS_ON, "scope": 16})
    assert (await client.get(_plan(job_id, list_id))).json()["presets"]["common"]["stale"] is True
    assert [p for k, p in sent if k == "ontime.presets"][-1]["common"] is None
    base = _plan(job_id, list_id)
    assert (await client.delete(f"{base}/presets/common")).status_code == 200
    assert (await client.delete(f"{base}/presets/common")).status_code == 404
    assert (await client.get(base)).json()["presets"]["common"] is None


# --- Link's account of the last cue ---------------------------------------------------------


async def test_the_last_cues_preset_report_is_kept_for_the_tab_and_bounded(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    report = {
        "job_id": job_id,
        "list_id": list_id,
        "event_id": "s2",
        "applied": [{"mic": 1, "person": "cia", "status": "adjusted", "junk": "dropped"}],
        "restored": [{"mic": 2, "status": "ok"}],
        "problems": [{"mic": 3, "person": "dan", "what": "x" * 500}]
        + [{"mic": i} for i in range(80)],
    }
    async with db_mod.SessionLocal() as db:
        row = await service.ingest_preset_report(db, UUID(utility["id"]), report)
    assert row is not None
    shown = (await client.get(_plan(job_id, list_id))).json()["presets"]["report"]
    assert shown["title"] == "Two" and shown["event_id"] == "s2"
    assert shown["applied"] == [{"mic": "1", "person": "cia", "status": "adjusted"}]  # no extras
    assert len(shown["problems"]) == 50 and len(shown["problems"][0]["what"]) == 80


async def test_a_preset_report_from_a_utility_the_plan_is_not_bound_to_is_ignored(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    other = (await client.post(f"{BASE}/sync/utilities", json={"name": "Other"})).json()
    async with db_mod.SessionLocal() as db:
        assert (
            await service.ingest_preset_report(
                db, UUID(other["id"]), {"job_id": job_id, "list_id": list_id, "event_id": "s1"}
            )
            is None
        )
    assert (await client.get(_plan(job_id, list_id))).json()["presets"]["report"] is None


# --- the preset editor ---------------------------------------------------------------------

EDIT_BLOB = {
    "data": {
        "eq": {"generic": {"bands.1.gain": 0.0, "on": True, "bands": [{"filterType": 0}]}},
        "dyn": {"generic": {"thr": -23.0, "ratio": 1.0, "on": False}},
        "gate": {"generic": {"thr": -30.0, "hold": 10.0}},
        "eqMisc": {"generic": {"preamp.filter.0.on": False}},
    },
    "scope": 24,
    "channel": {"offset": 0, "type": 0},
}
DESCRIPTIONS = {
    "gate": {
        "thr": {
            "title": "Thr",
            "type": "float",
            "unit": " dB",
            "min": -72.0,
            "max": 18.0,
            "delta": 0.1,
        }
    },
    "dyn": {"thr": {"title": "Thr", "type": "float", "unit": " dB", "min": -60.0, "max": 0.0}},
    "junk": {"x": {"title": "x"}},
}


async def _with_person_preset(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="person", key="anna", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"], blob=EDIT_BLOB)
    return job_id, list_id, ids, utility


def _values(job_id, list_id):
    return f"{_plan(job_id, list_id)}/presets/values"


async def test_the_editor_gets_only_the_editable_scalars_never_the_whole_blob(client, sent):
    job_id, list_id, ids, utility = await _with_person_preset(client, sent)
    res = await client.get(_values(job_id, list_id), params={"kind": "person", "key": "anna"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["values"] == {
        "eq": {"bands.1.gain": 0.0, "on": True},  # the band list is not a scalar
        "dyn": {"thr": -23.0, "ratio": 1.0, "on": False},
        "gate": {"thr": -30.0, "hold": 10.0},
    }
    assert "eqMisc" not in json.dumps(body)  # the high-pass filter is not offered
    assert (
        await client.get(_values(job_id, list_id), params={"kind": "person", "key": "nobody"})
    ).status_code == 404


async def test_an_edit_changes_existing_values_and_reaches_link_at_once(client, sent):
    job_id, list_id, ids, utility = await _with_person_preset(client, sent)
    res = await client.put(
        _values(job_id, list_id),
        json={
            "kind": "person",
            "key": "anna",
            "values": {"gate": {"thr": -35.0}, "dyn": {"on": True, "ratio": 3}},
        },
    )
    assert res.status_code == 200, res.text
    assert (
        res.json()["values"]["gate"]["thr"] == -35.0 and res.json()["values"]["dyn"]["on"] is True
    )
    assert res.json()["edited_at"]
    pushed = [p for k, p in sent if k == "ontime.presets"][-1]["people"]["anna"]["data"]
    assert pushed["gate"]["generic"]["thr"] == -35.0 and pushed["gate"]["generic"]["hold"] == 10.0
    assert pushed["eqMisc"] == EDIT_BLOB["data"]["eqMisc"]  # everything else is untouched
    # the browser still never gets the blob, only metadata
    state = (await client.get(_plan(job_id, list_id))).json()
    assert "preamp" not in json.dumps(state)


@pytest.mark.parametrize(
    ("values", "why"),
    [
        ({"eqMisc": {"preamp.filter.0.on": True}}, "cannot be edited"),  # not a whitelisted section
        ({"gate": {"nope": 1.0}}, "not editable"),  # cannot add a key
        ({"gate": {"thr": True}}, "wrong type"),  # a number is not a switch
        ({"dyn": {"on": 1}}, "wrong type"),  # a switch is not a number
        ({"eq": {"bands": 3}}, "not editable"),  # a list is not a scalar
        ({"compressor": {"thr": 1.0}}, "cannot be edited"),  # unknown section
    ],
)
async def test_edits_that_would_break_the_blob_are_refused_and_change_nothing(
    client, sent, values, why
):
    job_id, list_id, ids, utility = await _with_person_preset(client, sent)
    res = await client.put(
        _values(job_id, list_id), json={"kind": "person", "key": "anna", "values": values}
    )
    assert res.status_code == 422 and why in res.text, res.text
    after = (
        await client.get(_values(job_id, list_id), params={"kind": "person", "key": "anna"})
    ).json()
    assert after["values"]["gate"]["thr"] == -30.0 and after["edited_at"] is None


async def test_edits_outside_the_consoles_range_are_refused_once_it_is_described(client, sent):
    job_id, list_id, ids, utility = await _with_person_preset(client, sent)
    await client.post(f"{_plan(job_id, list_id)}/presets/describe", json={"channel_id": ids[0]})
    request = [p for k, p in sent if k == "preset.describe"][-1]
    assert request["channel_number"] == 1 and request["scope"] == 24
    async with db_mod.SessionLocal() as db:
        row = await service.ingest_described(
            db,
            UUID(utility["id"]),
            {
                "request_id": request["request_id"],
                "job_id": job_id,
                "list_id": list_id,
                "ok": True,
                "sections": DESCRIPTIONS,
            },
        )
    assert row is not None
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["presets"]["described"] is True
    body = (
        await client.get(_values(job_id, list_id), params={"kind": "person", "key": "anna"})
    ).json()
    assert body["definitions"]["gate"]["thr"]["max"] == 18.0 and "junk" not in body["definitions"]
    too_loud = await client.put(
        _values(job_id, list_id),
        json={"kind": "person", "key": "anna", "values": {"gate": {"thr": 40.0}}},
    )
    assert too_loud.status_code == 422 and "between -72.0 and 18.0" in too_loud.text
    fine = await client.put(
        _values(job_id, list_id),
        json={"kind": "person", "key": "anna", "values": {"gate": {"thr": 18.0}}},
    )
    assert fine.status_code == 200


async def test_a_description_for_a_request_nobody_waits_for_is_ignored(client, sent):
    job_id, list_id, ids, utility = await _with_person_preset(client, sent)
    async with db_mod.SessionLocal() as db:
        assert (
            await service.ingest_described(
                db,
                UUID(utility["id"]),
                {
                    "request_id": "old",
                    "job_id": job_id,
                    "list_id": list_id,
                    "ok": True,
                    "sections": DESCRIPTIONS,
                },
            )
            is None
        )


async def test_the_common_baseline_and_a_mics_own_baseline_can_be_edited_too(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="common", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"], blob=EDIT_BLOB)
    await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[1])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"], blob=EDIT_BLOB)
    url = _values(job_id, list_id)
    assert (
        await client.put(url, json={"kind": "common", "values": {"dyn": {"thr": -30.0}}})
    ).status_code == 200
    own = await client.put(
        url, json={"kind": "baseline", "key": ids[1], "values": {"dyn": {"thr": -10.0}}}
    )
    assert own.status_code == 200
    table = [p for k, p in sent if k == "ontime.presets"][-1]
    assert table["common"]["blob"]["data"]["dyn"]["generic"]["thr"] == -30.0
    assert table["baselines"]["2"]["data"]["dyn"]["generic"]["thr"] == -10.0
    # nothing captured for a mic yet: 404, not an empty editor
    assert (await client.get(url, params={"kind": "baseline", "key": ids[0]})).status_code == 404


# --- ranges are read from the console without asking ---------------------------------------


async def test_the_first_capture_makes_the_api_ask_link_for_the_consoles_ranges(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="person", key="anna", channel_id=ids[0])
    request_id = _requested(sent)["request_id"]
    captured = {
        "type": "preset.captured",
        "payload": {
            "request_id": request_id,
            "job_id": job_id,
            "list_id": list_id,
            "ok": True,
            "blob": EDIT_BLOB,
        },
    }

    def described(received: list[dict]) -> dict:
        # Link answers the describe request the API sent after the capture
        asked = [m for m in received if m["type"] == "preset.describe"][-1]
        return {
            "type": "preset.described",
            "payload": {
                "request_id": asked["payload"]["request_id"],
                "job_id": job_id,
                "list_id": list_id,
                "ok": True,
                "sections": DESCRIPTIONS,
            },
        }

    socket = _ScriptedSocket(utility["token"], [captured, described])
    await _run_socket(socket)
    asked = socket.of_type("preset.describe")
    assert asked and asked[0]["utility_only"] is True
    assert asked[0]["payload"]["channel_number"] == 1 and asked[0]["payload"]["scope"] == 24
    # the ranges are now known without anyone pressing a button
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["presets"]["described"] is True


async def test_a_capture_does_not_ask_again_once_the_ranges_are_known(client, sent):
    job_id, list_id, ids, utility = await _with_person_preset(client, sent)
    await client.post(f"{_plan(job_id, list_id)}/presets/describe", json={"channel_id": ids[0]})
    request = [p for k, p in sent if k == "preset.describe"][-1]
    async with db_mod.SessionLocal() as db:
        await service.ingest_described(
            db,
            UUID(utility["id"]),
            {
                "request_id": request["request_id"],
                "job_id": job_id,
                "list_id": list_id,
                "ok": True,
                "sections": DESCRIPTIONS,
            },
        )
    await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[1])
    async with db_mod.SessionLocal() as db:
        row = await service.ingest_captured(
            db,
            UUID(utility["id"]),
            {
                "request_id": _requested(sent)["request_id"],
                "job_id": job_id,
                "list_id": list_id,
                "ok": True,
                "blob": EDIT_BLOB,
            },
        )
        assert "want_describe" not in service.presets_of(row)


# --- learning from the show (persons only) --------------------------------------------------

LEARN_ON = {**PRESETS_ON, "learn": True}
TWEAKED = {**BLOB, "data": {"eq": {"generic": {"bands.1.gain": 7.0, "marker": "TWEAKED"}}}}
TWEAKED_AGAIN = {**BLOB, "data": {"eq": {"generic": {"bands.1.gain": 8.0, "marker": "AGAIN"}}}}


async def _learn(utility, job_id, list_id, blob, key="anna", mic=1):
    async with db_mod.SessionLocal() as db:
        return await service.ingest_learned(
            db,
            UUID(utility["id"]),
            {"job_id": job_id, "list_id": list_id, "key": key, "channel_number": mic, "blob": blob},
        )


async def test_what_the_show_changed_updates_that_persons_preset_and_keeps_the_old_one(
    client, sent
):
    job_id, list_id, ids, utility = await _presets_plan(client, presets=LEARN_ON)
    await _capture(client, job_id, list_id, kind="person", key="anna", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    assert await _learn(utility, job_id, list_id, TWEAKED) is not None
    state = (await client.get(_plan(job_id, list_id))).json()
    meta = state["presets"]["people"]["anna"]
    assert meta["learned_at"] and meta["can_revert"] is True and meta["source"] == "Mic 1 (show)"
    assert "TWEAKED" not in json.dumps(state)  # the blob stays out of the read model
    async with db_mod.SessionLocal() as db:
        (table,) = await service.presets_payloads(db, UUID(utility["id"]))
    assert table["people"]["anna"] == TWEAKED and table["learn"] is True
    # a second tweak keeps the version from BEFORE the show, not every intermediate one
    assert await _learn(utility, job_id, list_id, TWEAKED_AGAIN) is not None
    revert = await client.post(f"{_plan(job_id, list_id)}/presets/people/anna/revert")
    assert revert.status_code == 200, revert.text
    async with db_mod.SessionLocal() as db:
        (after,) = await service.presets_payloads(db, UUID(utility["id"]))
    assert after["people"]["anna"] == BLOB  # back to what was captured
    assert revert.json()["presets"]["people"]["anna"]["can_revert"] is False
    assert (
        await client.post(f"{_plan(job_id, list_id)}/presets/people/anna/revert")
    ).status_code == 404


async def test_a_person_without_a_preset_gets_one_from_the_show_and_cannot_undo_it(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client, presets=LEARN_ON)
    assert await _learn(utility, job_id, list_id, TWEAKED, key="bo", mic=2) is not None
    meta = (await client.get(_plan(job_id, list_id))).json()["presets"]["people"]["bo"]
    assert meta["can_revert"] is False  # there was nothing before it: delete it instead
    assert (await client.delete(f"{_plan(job_id, list_id)}/presets/people/bo")).status_code == 200


async def test_the_show_never_changes_a_baseline(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client, presets=LEARN_ON)
    await _capture(client, job_id, list_id, kind="common", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    await _capture(client, job_id, list_id, kind="baseline", channel_id=ids[1])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    await _learn(utility, job_id, list_id, TWEAKED, key="anna")
    async with db_mod.SessionLocal() as db:
        (table,) = await service.presets_payloads(db, UUID(utility["id"]))
    # the common and the per-mic baseline are exactly what was captured
    assert table["common"]["blob"] == BLOB and table["baselines"] == {"2": BLOB}
    # and a learned report cannot even name a baseline: only person keys are accepted
    assert await _learn(utility, job_id, list_id, TWEAKED, key="common") is None


@pytest.mark.parametrize(
    "why",
    [
        "learning off",
        "presets off",
        "unknown person",
        "wrong scope",
        "other utility",
        "not a preset",
    ],
)
async def test_learned_reports_that_should_not_count_are_ignored(client, sent, why):
    presets = {"learning off": PRESETS_ON, "presets off": {**LEARN_ON, "enabled": False}}.get(
        why, LEARN_ON
    )
    job_id, list_id, ids, utility = await _presets_plan(client, presets=presets)
    who = utility
    if why == "other utility":
        who = (await client.post(f"{BASE}/sync/utilities", json={"name": "Other"})).json()
    key = "nobody" if why == "unknown person" else "anna"
    blob = (
        {**TWEAKED, "scope": 16}
        if why == "wrong scope"
        else ({"junk": 1} if why == "not a preset" else TWEAKED)
    )
    assert await _learn(who, job_id, list_id, blob, key=key) is None
    assert (await client.get(_plan(job_id, list_id))).json()["presets"]["people"] == {}


async def test_a_resent_identical_report_does_not_push_the_undo_copy_out(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client, presets=LEARN_ON)
    await _capture(client, job_id, list_id, kind="person", key="anna", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"])
    assert await _learn(utility, job_id, list_id, TWEAKED) is not None
    assert await _learn(utility, job_id, list_id, TWEAKED) is None  # same again: nothing new
    assert (
        await client.post(f"{_plan(job_id, list_id)}/presets/people/anna/revert")
    ).status_code == 200


async def test_a_learned_report_over_the_socket_reaches_link_as_a_new_table(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client, presets=LEARN_ON)
    learned = {
        "type": "preset.learned",
        "payload": {
            "job_id": job_id,
            "list_id": list_id,
            "key": "anna",
            "channel_number": 1,
            "blob": TWEAKED,
        },
    }
    socket = _ScriptedSocket(utility["token"], [learned])
    await _run_socket(socket)
    tables = socket.of_type("ontime.presets")
    assert len(tables) >= 2  # the greeting's table, then the one carrying the learned preset
    assert tables[-1]["payload"]["people"]["anna"] == TWEAKED


# --- more editable sections ----------------------------------------------------------------

WIDE_BLOB = {
    "data": {
        **EDIT_BLOB["data"],
        "headamp": {"pad": False, "+48v": False, "gain": 5.0},
        "cfg": {"generic": {"preamp.inv": False, "grp.mute.0": False, "grp.dca.3": True}},
        "delay": {"generic": {"delay.time": 0.0, "delay.on": False}},
        "main": {"generic": {"mix.lvl": -90.0, "mix.pan": 0.0, "mix.stOn": True}},
        "sends": {
            "generic": {
                "mix.sends.2_0.lvl": -90.0,
                "mix.sends.2_0.on": False,
                "mix.sends.4_1.tap": 5,
            }
        },
        "routing": {"mixer": {"cfg.in.0.sink.0.src": 43}},
        "name": {"generic": {"name": "", "color": 2}},
    },
    "scope": 24,
    "channel": {"offset": 0, "type": 0},
}


async def test_headamp_config_delay_main_and_sends_can_be_edited_but_routing_and_name_cannot(
    client, sent
):
    job_id, list_id, ids, utility = await _presets_plan(client)
    await _capture(client, job_id, list_id, kind="person", key="anna", channel_id=ids[0])
    await _answer(utility, job_id, list_id, _requested(sent)["request_id"], blob=WIDE_BLOB)
    url = _values(job_id, list_id)
    body = (await client.get(url, params={"kind": "person", "key": "anna"})).json()
    assert body["values"]["headamp"] == {
        "pad": False,
        "+48v": False,
        "gain": 5.0,
    }  # not under "generic"
    assert body["values"]["sends"]["mix.sends.4_1.tap"] == 5
    assert (
        "routing" not in body["values"] and "name" not in body["values"]
    )  # the patch is not edited
    edit = {
        "headamp": {"gain": 12.0, "pad": True},
        "delay": {"delay.time": 3.5, "delay.on": True},
        "main": {"mix.lvl": -10.0},
        "cfg": {"grp.mute.0": True, "preamp.inv": True},
        "sends": {"mix.sends.2_0.lvl": -20.0, "mix.sends.2_0.on": True},
    }
    res = await client.put(url, json={"kind": "person", "key": "anna", "values": edit})
    assert res.status_code == 200, res.text
    pushed = [p for k, p in sent if k == "ontime.presets"][-1]["people"]["anna"]["data"]
    assert pushed["headamp"] == {"pad": True, "+48v": False, "gain": 12.0}  # +48V was not asked for
    assert (
        pushed["main"]["generic"]["mix.lvl"] == -10.0
        and pushed["sends"]["generic"]["mix.sends.2_0.on"] is True
    )
    assert (
        pushed["routing"] == WIDE_BLOB["data"]["routing"]
        and pushed["name"] == WIDE_BLOB["data"]["name"]
    )
    # the patch and the name stay out of reach, and so does a key that is not there
    for bad in ({"routing": {"mixer": 1}}, {"name": {"name": "x"}}, {"headamp": {"phantom": True}}):
        refused = await client.put(url, json={"kind": "person", "key": "anna", "values": bad})
        assert refused.status_code == 422, bad


# --- review fixes ---------------------------------------------------------------------------


async def test_saving_the_connection_form_never_resets_the_person_presets_settings(client, sent):
    """Regression: the form and the live-names switch do not send the presets block, and the server
    stored the defaults, switching presets off and making every captured blob "out of date"."""
    selection = None
    job_id, list_id, ids, utility = await _presets_plan(client)
    selection = [ids[1]]
    custom = {
        "enabled": True,
        "scope": 16,
        "reapply_same": True,
        "learn": True,
        "common_channel_ids": selection,
        "fade_enabled": False,
        "fade_ms": 400,
        "fade_sections": ["eq"],
    }
    await _configure(client, job_id, list_id, utility["id"], presets=custom)
    stored = (await client.get(_plan(job_id, list_id))).json()["config"]["presets"]
    assert stored == custom
    # an ordinary save (no presets block), then the live-names switch, then a field rename
    await _configure(client, job_id, list_id, utility["id"])
    await _configure(client, job_id, list_id, utility["id"], live_names=False)
    await _configure(client, job_id, list_id, utility["id"], solist_field="Solist", ignored=["x"])
    assert (await client.get(_plan(job_id, list_id))).json()["config"]["presets"] == custom


async def test_presets_get_the_song_table_even_when_live_names_are_off(client, sent):
    job_id, list_id, utility, _ = await _accepted(client, sent)
    await _configure(client, job_id, list_id, utility["id"], live_names=False, presets=PRESETS_ON)
    async with db_mod.SessionLocal() as db:
        (live,) = await service.live_payloads(db, UUID(utility["id"]))
        (presets,) = await service.presets_payloads(db, UUID(utility["id"]))
    assert live["names"] is False and live["enabled"] is True
    people = {tuple(e["persons"]) for entries in live["songs"].values() for e in entries}
    assert people == {("anna",), ("bo",), ("cia",), ("dan",)}  # who is on which mic: still sent
    assert presets["enabled"] is True  # presets depend only on an accepted plan, not on the names


async def test_a_malformed_preset_report_is_ignored_instead_of_raising(client, sent):
    job_id, list_id, ids, utility = await _presets_plan(client)
    async with db_mod.SessionLocal() as db:
        row = await service.ingest_preset_report(
            db,
            UUID(utility["id"]),
            {
                "job_id": job_id,
                "list_id": list_id,
                "event_id": "s1",
                "applied": {"mic": 1},  # an object, not a list
                "restored": "nope",
                "problems": None,
            },
        )
    assert row is not None  # no TypeError inside the socket loop
    report = (await client.get(_plan(job_id, list_id))).json()["presets"]["report"]
    assert report["applied"] == report["restored"] == report["problems"] == []


async def test_a_writer_re_reads_the_presets_so_it_cannot_erase_another_writers_change(
    client, sent
):
    """Regression: every presets writer read-modify-wrote the JSON column from a possibly stale
    row, so an edit could silently erase a cue report that landed meanwhile (and the reverse)."""
    job_id, list_id, ids, utility = await _presets_plan(client)
    async with db_mod.SessionLocal() as stale_session:
        stale = await service.find_row(stale_session, UUID(job_id), UUID(list_id))
        assert "report" not in service.presets_of(stale)  # what the slow writer loaded
        # meanwhile another writer (Link's cue report over the socket) commits
        async with db_mod.SessionLocal() as other:
            await service.ingest_preset_report(
                other,
                UUID(utility["id"]),
                {
                    "job_id": job_id,
                    "list_id": list_id,
                    "event_id": "s1",
                    "applied": [],
                    "restored": [],
                    "problems": [],
                },
            )
        # the slow writer takes the lock first, which re-reads: it now sees the report
        await service.lock_row(stale_session, stale)
        assert service.presets_of(stale).get("report") is not None


# --- how many mics the show needs ------------------------------------------------------------


async def test_the_state_carries_the_mic_need_and_follows_the_rules(client):
    job_id, list_id, _ids, utility = await _setup(client, mics=3, tick=2)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    # SHOW: Anna+Bo, Bo+Cia, Dan. With the default gap (1) Anna and Cia cannot share (two songs
    # apart is fine) but Dan follows Cia directly, so the count is what the rules say, not one each.
    need = (await client.get(_plan(job_id, list_id))).json()["need"]
    assert need["available"] is True
    assert need["one_per_person"] == 4
    assert 1 <= need["needed"] <= 4
    assert need["pool"] == 2
    assert need["total"] == need["needed"] + need["spares"]
    assert need["missing"] == max(0, need["total"] - 2)

    # the rules are stored, per list, and change the answer
    state = await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        need={"gap_songs": 0, "max_people_per_mic": 1, "allow_change": False, "spare_mics": 2},
    )
    need = state["need"]
    assert need["needed"] == 4  # one mic per person
    assert need["spares"] == 2 and need["total"] == 6
    assert state["config"]["need"]["max_people_per_mic"] == 1


async def test_mic_types_split_the_count_and_an_omitted_block_keeps_what_is_stored(client):
    job_id, list_id, _ids, utility = await _setup(client, mics=3, tick=2)
    await _configure(client, job_id, list_id, utility["id"], need={"gap_songs": 0})
    await _ingest(utility["id"], job_id, list_id)
    state = await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        need={"gap_songs": 0},
        person_types={"Anna": "headset", "Dan": "handheld"},
    )
    # names are stored as keys; a handheld is the default so it is not stored
    assert state["config"]["person_types"] == {"anna": "headset"}
    assert {t["type"] for t in state["need"]["types"]} == {"handheld", "headset"}

    # the connection form does not send need / person_types: they must survive its save
    state = await _configure(client, job_id, list_id, utility["id"])
    assert state["config"]["person_types"] == {"anna": "headset"}
    assert state["config"]["need"]["gap_songs"] == 0


async def test_the_need_rejects_unknown_types_and_out_of_range_rules(client):
    job_id, list_id, _ids, utility = await _setup(client, mics=2, tick=2)
    body = {"utility_id": utility["id"], "roles": [], "ignored": []}
    url = f"{BASE}/jobs/{job_id}/mic-plan/{list_id}/config"
    assert (await client.put(url, json={**body, "person_types": {"x": "banjo"}})).status_code == 422
    assert (await client.put(url, json={**body, "need": {"gap_songs": 99}})).status_code == 422
    assert (
        await client.put(url, json={**body, "need": {"max_people_per_mic": 0}})
    ).status_code == 422


async def test_there_is_no_need_before_a_rundown(client):
    job_id, list_id, _ids, _utility = await _setup(client, mics=2, tick=2)
    assert (await client.get(_plan(job_id, list_id))).json()["need"] == {"available": False}


async def test_the_mic_plan_report_prints_the_accepted_plan_songs_changeovers_and_patch(
    client, sent
):
    """The built-in mic plan report reads the accepted plan (same tables as the crew view):
    mics per song, the changeovers between songs, and the channel patch of the mics in use."""
    from app.domains.reports.micplan_context import mic_plan_rows

    job_id, list_id, ids, utility = await _setup(client)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    async with db_mod.SessionLocal() as db:
        # a suggestion nobody accepted is nobody's mic: nothing to print yet
        assert await mic_plan_rows(db, UUID(job_id)) == {
            "mic_songs": [],
            "mic_changes": [],
            "mic_patch": [],
            "mic_matrix": [],
            "mic_pool": [],
            "mic_matrix__columns": [],
        }
    # a wireless mic: the pack and frequency show next to the person on it
    await _patch_attrs(
        client,
        job_id,
        {"id": ids[0]},
        {"wireless_pack": "Pack A", "wireless_frequency_mhz": 518.125, "device": "SM58"},
    )
    await _accept(client, job_id, list_id)

    async with db_mod.SessionLocal() as db:
        rows = await mic_plan_rows(db, UUID(job_id))
    songs = {(r["song"], r["person"]) for r in rows["mic_songs"]}
    assert songs == {
        ("One", "Anna"),
        ("One", "Bo"),
        ("Two", "Bo"),
        ("Two", "Cia"),
        ("Three", "Dan"),
    }
    assert {r["channel_number"] for r in rows["mic_songs"]} <= {1, 2}
    wireless = [r for r in rows["mic_songs"] if r["wireless_pack"]]
    assert wireless and all(r["wireless_pack"] == "Pack A" for r in wireless)
    assert all("518.125" in r["wireless_frequency"] for r in wireless)
    # the first song hands out every mic (nobody was on them: empty "from"); a later song lists
    # only mics whose person changed, and a mic left idle shows an empty "to"
    first = [r for r in rows["mic_changes"] if r["song"] == "One"]
    assert first and all(r["from_person"] == "" for r in first)
    assert any(r["song"] == "Three" and r["to_person"] == "Dan" for r in rows["mic_changes"])
    assert any(r["song"] == "Three" and r["to_person"] == "" for r in rows["mic_changes"])
    patch = {r["channel_number"]: r for r in rows["mic_patch"]}
    assert set(patch) == {r["channel_number"] for r in rows["mic_songs"]}
    assert patch[1]["source"] == "SM58" and patch[1]["source_label"] == "Mic 1"

    # the overview report: one row per song (so "include all" fits one line), one column per mic in
    # use, and a switch marked with » in front of the person who picks the mic up
    columns = {c["key"]: c["label"] for c in rows["mic_matrix__columns"]}
    assert set(columns) == {f"m{r['channel_number']}" for r in rows["mic_songs"]}
    # the song cell is "Title (cue)" when the rundown has a cue
    titles = [r["song"].split(" (")[0] for r in rows["mic_matrix"]]
    assert titles == ["One", "Two", "Three"]
    first = rows["mic_matrix"][0]
    assert {first[k] for k in columns if k in first} == {"» Anna", "» Bo"}
    # who is on which mic, per song, matches the per-song table
    for title, matrix_row in zip(titles, rows["mic_matrix"], strict=True):
        names = {v.removeprefix("» ") for k, v in matrix_row.items() if k != "song"}
        assert names == {r["person"] for r in rows["mic_songs"] if r["song"] == title}
    # the pool summary lists each shared mic with its people (``need`` has no pool before a rundown
    # is configured, but this plan has one): every person appears under exactly one mic
    pooled = [n for r in rows["mic_pool"] for n in r["people"].split(", ")]
    assert rows["mic_pool"] and len(pooled) == len(set(pooled))
    assert rows["mic_pool"][0]["mic_type"] == "handheld"

    # and the template is seeded and renders through the ordinary report endpoints
    preview = await client.get(f"{BASE}/reports/jobs/{job_id}/audio/mic-plan/preview")
    assert preview.status_code == 200, preview.text
    pdf = await client.get(f"{BASE}/reports/jobs/{job_id}/audio/mic-plan/pdf")
    assert pdf.status_code == 200, pdf.text
    assert pdf.content.startswith(b"%PDF")
    swedish = await client.get(f"{BASE}/reports/types", params={"locale": "sv"})
    assert next(t for t in swedish.json() if t["report_type"] == "mic-plan")["name"] == "Mikplan"
    # the overview tables: the data-driven mic columns become headings, and the pool's type cell is
    # worded per locale (the PDF is compressed, so the table HTML is what is checked)
    from app.domains.reports.registry import REPORT_DEFINITIONS_BY_KEY
    from app.domains.reports.render import _report_table_html

    definition = REPORT_DEFINITIONS_BY_KEY["audio.mic-plan-overview"]
    context = {**rows}
    matrix_html = _report_table_html(definition, context, "mic_matrix", "en")
    assert "<th>Mic 1</th>" in matrix_html and "<td>» Anna</td>" in matrix_html
    assert "Handheld · " in _report_table_html(definition, context, "mic_pool", "en")
    assert "Handhållen · " in _report_table_html(definition, context, "mic_pool", "sv")
    overview_pdf = await client.get(f"{BASE}/reports/jobs/{job_id}/audio/mic-plan-overview/pdf")
    assert overview_pdf.status_code == 200 and overview_pdf.content.startswith(b"%PDF")
    # "Who uses which mic" always starts its own page: two pages even for this three-song show
    import io

    from pypdf import PdfReader

    pages = PdfReader(io.BytesIO(overview_pdf.content)).pages
    assert len(pages) == 2
    assert "Who uses which mic" not in pages[0].extract_text()
    assert "Who uses which mic" in pages[1].extract_text()


# --- saved plans, lock -----------------------------------------------------------------------


async def test_saving_the_config_keeps_the_lock_and_saved_plans(client, sent):
    job_id, list_id, ids, utility = await _setup(client, mics=3, tick=3)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    await _accept(client, job_id, list_id)
    await client.post(f"{_plan(job_id, list_id)}/versions", json={"name": "Dress rehearsal"})
    await client.put(f"{_plan(job_id, list_id)}/lock", json={"locked": False})
    state = await _configure(client, job_id, list_id, utility["id"], ignored=["x"])
    config = state["config"]
    assert config["locked"] is False
    assert [v["name"] for v in config["versions"]] == ["Dress rehearsal"]


async def _change_dans_mic(client, job_id, list_id, utility, accepted_state):
    """Ask for Dan on a mic nobody has (strength 5 beats the cost of moving) and accept it.

    Needs a list with a spare mic: sharing with someone who sings in the next song would cost
    more (changeover) than the wish is worth.
    """
    mics = {p["key"]: p["accepted_channel_id"] for p in accepted_state["people"]}
    spare = next(c["id"] for c in accepted_state["channels"] if c["id"] not in mics.values())
    await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        mic_preferences={spare: {"person_key": "dan", "priority": 0, "strength": 5}},
    )
    return await _accept(client, job_id, list_id)


async def test_a_saved_plan_can_be_returned_to_but_only_through_an_accept(client, sent):
    job_id, list_id, ids, utility = await _setup(client, mics=5, tick=5)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    # nothing accepted yet: nothing to save
    early = await client.post(f"{_plan(job_id, list_id)}/versions", json={"name": "Too early"})
    assert early.status_code == 409
    first = await _accept(client, job_id, list_id)
    original = {c["id"]: c["plan_names"] for c in first["channels"]}

    saved = await client.post(f"{_plan(job_id, list_id)}/versions", json={"name": "Plan A"})
    assert saved.status_code == 201, saved.text
    version = saved.json()["config"]["versions"][0]
    assert version["name"] == "Plan A" and version["assignments"]

    # change the plan (a wish for Dan on another mic) and accept it
    changed = await _change_dans_mic(client, job_id, list_id, utility, first)
    assert {c["id"]: c["plan_names"] for c in changed["channels"]} != original

    # restoring changes nothing yet: it is a proposal flagged as a restore, whose pins override the
    # wish for as long as it is pending (and survive a save of the connection form)
    res = await client.post(f"{_plan(job_id, list_id)}/versions/{version['id']}/restore")
    assert res.status_code == 200, res.text
    state = res.json()
    assert state["proposal"]["reason"] == "restore" and state["restore_missing"] == 0
    assert {c["id"]: c["plan_names"] for c in state["channels"]} != original
    state = await _configure(client, job_id, list_id, utility["id"])
    assert state["config"]["manual"] and state["proposal"]["reason"] == "restore"
    restored = await _accept(client, job_id, list_id)
    assert {c["id"]: c["plan_names"] for c in restored["channels"]} == original
    # the pins were only for the restore: they are gone once it is accepted
    assert restored["config"]["manual"] == {}

    # and a saved plan can be deleted, once
    gone = await client.delete(f"{_plan(job_id, list_id)}/versions/{version['id']}")
    assert gone.json()["config"]["versions"] == []
    assert (
        await client.delete(f"{_plan(job_id, list_id)}/versions/{version['id']}")
    ).status_code == 404


async def test_declining_a_restore_drops_its_pins(client, sent):
    job_id, list_id, ids, utility = await _setup(client, mics=5, tick=5)
    await _configure(client, job_id, list_id, utility["id"])
    await _ingest(utility["id"], job_id, list_id)
    first = await _accept(client, job_id, list_id)
    saved = await client.post(f"{_plan(job_id, list_id)}/versions", json={"name": "Plan A"})
    version = saved.json()["config"]["versions"][0]
    await _change_dans_mic(client, job_id, list_id, utility, first)

    state = (await client.post(f"{_plan(job_id, list_id)}/versions/{version['id']}/restore")).json()
    assert state["config"]["manual"]
    declined = await client.post(
        f"{_plan(job_id, list_id)}/decline", json={"proposal_id": state["proposal"]["id"]}
    )
    assert declined.status_code == 200, declined.text
    assert declined.json()["config"]["manual"] == {}


async def test_a_plan_is_locked_by_default_and_the_lock_can_be_switched_off(client, sent):
    job_id, list_id, _, _ = await _setup(client)
    assert (await client.get(_plan(job_id, list_id))).json()["config"]["locked"] is True
    off = await client.put(f"{_plan(job_id, list_id)}/lock", json={"locked": False})
    assert off.json()["config"]["locked"] is False
    # the choice is kept (a stored value is never replaced by the default)
    assert (await client.get(_plan(job_id, list_id))).json()["config"]["locked"] is False


async def test_a_locked_plan_does_not_move_anyone_when_the_rundown_changes(client, sent):
    job_id, list_id, ids, utility = await _accepted_plan(client, sent)
    before = {
        p["key"]: p["accepted_channel_id"]
        for p in (await client.get(_plan(job_id, list_id))).json()["people"]
    }
    res = await client.put(f"{_plan(job_id, list_id)}/lock", json={"locked": True})
    assert res.json()["config"]["locked"] is True
    # Eva joins song three with Dan: a new person, everyone else must stay where they are
    changed = [*SHOW[:2], _event("s3", "Three", solist="Dan, Eva")]
    await _ingest(utility["id"], job_id, list_id, events=changed, revision=9)
    proposal = await _proposal(client, job_id, list_id)
    by_key = {a["key"]: a["channel_id"] for a in proposal["assignments"]}
    assert {k: by_key[k] for k in before if before[k]} == {k: v for k, v in before.items() if v}


async def test_a_preference_changed_under_the_lock_is_proposed_and_survives_a_rundown_poll(
    client, sent
):
    # The lock stops a *rundown* change from moving anyone, not something the user asks for: a new
    # preference is proposed (and still needs an accept), and stays proposed through a poll.
    job_id, list_id, ids, utility = await _accepted_plan(client, sent)
    state = (await client.get(_plan(job_id, list_id))).json()
    assert state["config"]["locked"] is True
    on = {p["key"]: p["accepted_channel_id"] for p in state["people"]}
    other = next(i for i in ids if i != on["dan"])
    # priority 5 outweighs the cost of moving someone off their accepted mic
    state = await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        mic_preferences={other: {"person_key": "dan", "priority": 5}},
    )
    proposal = state["proposal"]
    assert proposal is not None and proposal["user_driven"] is True
    assert {a["key"]: a["channel_id"] for a in proposal["assignments"]}["dan"] == other
    # nothing is applied until it is accepted
    assert {p["key"]: p["accepted_channel_id"] for p in state["people"]}["dan"] == on["dan"]

    # Link re-sends the rundown while the proposal is pending: the same proposal is still there
    await _ingest(utility["id"], job_id, list_id, revision=9)
    again = await _proposal(client, job_id, list_id)
    assert again["id"] == proposal["id"]
    accepted = await _accept(client, job_id, list_id)
    assert {p["key"]: p["accepted_channel_id"] for p in accepted["people"]}["dan"] == other

    # once accepted, the lock holds again: a rundown poll moves nobody (the re-sent rundown still
    # has the old Ontime text, so a proposal may remain for that, but no mic changes)
    await _ingest(utility["id"], job_id, list_id, revision=10)
    after = await _proposal(client, job_id, list_id)
    assert after is None or (
        not after["channel_changes"]
        and {a["key"]: a["channel_id"] for a in after["assignments"]}["dan"] == other
    )


async def test_a_mics_rank_and_the_wish_for_people_are_stored_as_two_fields(client):
    job_id, list_id, ids, utility = await _setup(client, mics=2, tick=2)
    state = await _configure(
        client,
        job_id,
        list_id,
        utility["id"],
        mic_preferences={
            ids[0]: {"person_keys": ["Dan", "Cia"], "strength": 4, "priority": 2},
        },
    )
    assert state["config"]["mic_preferences"] == {
        ids[0]: {"person_key": "dan", "person_keys": ["dan", "cia"], "priority": 2, "strength": 4},
    }


async def test_saving_the_connection_form_unchanged_does_not_lift_the_lock(client, sent):
    job_id, list_id, ids, utility = await _accepted_plan(client, sent)
    state = await _configure(client, job_id, list_id, utility["id"])
    # nothing the plan is built from changed, so any proposal is not "asked for" by the user and
    # the lock keeps holding against the rundown
    assert not (state["proposal"] or {}).get("user_driven")
