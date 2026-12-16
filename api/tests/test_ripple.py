"""Ripple patch (issue #331): the rule set in ``ripple`` and the route that writes it.

The pure tests pin each rule of the module doc (numbers refer to it); the API tests check the
plan against the one socket rule (taken sockets, ``move``, split sources) and that a write lands
where every reader looks (the chain, the soft patch, a bus's outputs).
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.domains.audio import ripple
from app.domains.audio.ripple import BUS, CHANNEL, Port, Refused, Row
from app.main import app
from tests.test_patching import Job

# --- the rules (pure) -------------------------------------------------------------------------

PORTS = {
    ("sb", "in"): Port(24, "SB1", "In"),
    ("sb", "out"): Port(24, "SB1", "Out"),
    ("split", "in"): Port(8, "Split A", "In"),
    ("split", "out"): Port(8, "Split A", "Out"),
    ("desk", "in"): Port(48, "Desk", "Local in"),
    ("desk", "mix"): Port(16, "Desk", "Mix out"),
    ("di", "in"): Port(1, "DI", "In"),
    ("di", "out"): Port(1, "DI", "Out"),
    ("amp", "in"): Port(4, "Amp", "In"),
    # a second Split A, added when the first runs out (rule 9)
    ("split2", "in"): Port(8, "Split A (2)", "In"),
    ("split2", "out"): Port(8, "Split A (2)", "Out"),
    ("sb2", "in"): Port(24, "SB1 (2)", "In"),
    ("sb2", "out"): Port(24, "SB1 (2)", "Out"),
}


def ports(device_id, port_id):
    return PORTS.get((device_id, port_id))


NAMES = {"sb": "SB1", "split": "Split A", "desk": "Desk", "di": "DI", "amp": "Amp"}


def names(device_id):
    return NAMES.get(device_id, "A hop")


def hop(device, i, **sockets):
    """A point; ``sockets`` as in=(port, socket), out=(port, socket)."""
    point = {"point_id": f"{device}-{i}", "position": i, "device_id": device, "notes": "mine"}
    for side, (port, socket) in sockets.items():
        point.update({f"{side}_port": port, f"{side}_socket": socket})
    return point


def kick(**kw):
    """Kick: SB1 In 1 -> Out 1 -> Split A In 1 -> Out 1 -> Desk Local in 1 (the soft patch)."""
    points = [
        hop("sb", 0, **{"in": ("in", 1), "out": ("out", 1)}),
        hop("split", 1, **{"in": ("in", 1), "out": ("out", 1)}),
        hop("desk", 2, **{"in": ("in", 1)}),
    ]
    return Row(
        id="kick",
        label="Ch 1 Kick",
        number=1,
        width=1,
        points=kw.pop("points", points),
        dsp_source=kw.pop("dsp_source", {"device_id": "desk", "port_id": "in", "socket": 1}),
        **kw,
    )


def row(number, width=1, points=None, **kw):
    return Row(
        id=f"ch{number}",
        label=f"Ch {number}",
        number=number,
        width=width,
        points=points or [],
        **kw,
    )


def sockets_of(planned):
    return [(h["device_id"], h["direction"], h["socket"]) for h in planned["hops"]]


def test_every_hop_steps_one_socket_per_row_and_the_soft_patch_follows():
    """Rules 3, 4, 7, 8: a row with no chain gets a copy, a row with the same chain keeps its
    points (ids, notes) and gets the sockets; rows are taken in channel order, not as sent."""
    same = [
        hop("sb", 0, **{"in": ("in", 9), "out": ("out", 9)}),
        hop("split", 1, **{"in": ("in", 9)}),
        hop("desk", 2, **{"in": ("in", 9)}),
    ]
    same[0]["patch_label"] = "In 9"
    same[2]["patch_label"] = "Snare top"
    plan = ripple.plan(kick(), [row(3), row(2, points=same)], CHANNEL, ports, names)
    assert plan["fits"] == 2 and plan["overflow"] == []
    two, three = plan["rows"]
    assert (two["id"], three["id"]) == ("ch2", "ch3")
    for planned, n in ((two, 2), (three, 3)):
        assert sockets_of(planned) == [
            ("sb", "in", n),
            ("sb", "out", n),
            ("split", "in", n),
            ("split", "out", n),
            ("desk", "in", n),
        ]
        assert planned["dsp_source"] == {"device_id": "desk", "port_id": "in", "socket": n}
        assert planned["gaps"] == []
    # the row's own points are kept: ids and notes, an "In N" label for the old socket rewritten,
    # a typed label kept
    kept = two["points"]
    assert [p["point_id"] for p in kept] == ["sb-0", "split-1", "desk-2"]
    assert [p["notes"] for p in kept] == ["mine"] * 3
    assert [p["patch_label"] for p in kept] == ["In 2", "In 2", "Snare top"]
    # one write is one revision per point, though SB1's in and out both stepped
    assert [p["revision"] for p in kept] == [2, 2, 2]
    # a copy has fresh ids and no notes, and the template is untouched
    copied = three["points"]
    assert all(p["point_id"] not in ("sb-0", "split-1", "desk-2") for p in copied)
    assert [p["notes"] for p in copied] == ["", "", ""]
    assert [p["device_id"] for p in copied] == ["sb", "split", "desk"]
    assert kick().points[0]["in_socket"] == 1


def test_stereo_takes_two_sockets_on_odd_pairs_and_a_linked_pair_steps_normally():
    """Rule 5: native stereo is two sockets with L odd (a skipped socket is a gap); the legs of a
    linked pair are two mono rows."""
    plan = ripple.plan(
        kick(), [row(2, width=2), row(3), row(4), row(5), row(6, width=2)], CHANNEL, ports, names
    )
    first = {r["id"]: r["hops"][0]["sockets"] for r in plan["rows"]}
    assert first == {"ch2": [3, 4], "ch3": [5], "ch4": [6], "ch5": [7], "ch6": [9, 10]}
    gaps = {r["id"]: [g["socket"] for g in r["gaps"]] for r in plan["rows"]}
    # every stepped side skips the same socket
    assert gaps["ch2"] == [2] * 5 and gaps["ch6"] == [8] * 5
    assert gaps["ch3"] == gaps["ch4"] == gaps["ch5"] == []
    # a stereo template on an even socket is refused, not shifted
    even = kick()
    even.width = 2
    even.points[0]["in_socket"] = 2
    with pytest.raises(Refused, match="odd socket"):
        ripple.plan(even, [row(2)], CHANNEL, ports, names)


def test_out_of_sockets_names_the_port_and_the_rows_that_fit():
    """Rule 6: Split A has 8 sockets; from 6, rows 2-3 fit and the rest do not (a prefix)."""
    template = kick()
    for point in template.points:
        for side in ("in", "out"):
            if point.get(f"{side}_socket"):
                point[f"{side}_socket"] = 6
    template.dsp_source["socket"] = 6
    plan = ripple.plan(template, [row(n) for n in range(2, 7)], CHANNEL, ports, names)
    assert plan["fits"] == 2
    assert [r["fits"] for r in plan["rows"]] == [True, True, False, False, False]
    # only the split runs out (SB1 and the desk have room); both its sides are named
    assert [(o["label"], o["direction"], o["needed"], o["missing"]) for o in plan["overflow"]] == [
        ("Split A In", "in", 11, 3),
        ("Split A Out", "out", 11, 3),
    ]
    # once a row does not fit, a later narrower row does not slip in after it
    plan = ripple.plan(template, [row(2), row(3, width=2), row(4)], CHANNEL, ports, names)
    assert [r["fits"] for r in plan["rows"]] == [True, False, False]

    # rule 9: a second split carries on from its first socket, both sides at once, while SB1 and
    # the desk keep stepping; the row's chain runs through the new split in the old one's place
    rows = [row(n) for n in range(2, 7)]
    plan = ripple.plan(template, rows, CHANNEL, ports, names, {"split": "split2"})
    assert plan["fits"] == 5 and plan["overflow"] == []
    assert [sockets_of(r)[2:4] for r in plan["rows"]] == [
        [("split", "in", 7), ("split", "out", 7)],
        [("split", "in", 8), ("split", "out", 8)],
        [("split2", "in", 1), ("split2", "out", 1)],
        [("split2", "in", 2), ("split2", "out", 2)],
        [("split2", "in", 3), ("split2", "out", 3)],
    ]
    assert [sockets_of(r)[0][2] for r in plan["rows"]] == [7, 8, 9, 10, 11]  # SB1 steps on
    assert [p["device_id"] for p in plan["rows"][2]["points"]] == ["sb", "split2", "desk"]
    # a stereo row moving over starts on the new split's socket 1 (odd), no gap
    plan = ripple.plan(
        template, [row(2), row(3), row(4, width=2)], CHANNEL, ports, names, {"split": "split2"}
    )
    assert sockets_of(plan["rows"][2])[2] == ("split2", "in", 1)
    assert plan["rows"][2]["hops"][2]["sockets"] == [1, 2] and plan["rows"][2]["gaps"] == []
    # a copy of another device does not help the one that runs out: the split still overflows
    plan = ripple.plan(template, rows, CHANNEL, ports, names, {"sb": "sb2"})
    assert plan["fits"] == 2 and {o["label"] for o in plan["overflow"]} == {
        "Split A In",
        "Split A Out",
    }
    # a row moving over with a side of its own the ripple does not step (an Out on the last hop
    # that the template leaves unset) is refused: it would name a socket on the new split
    short = kick(
        points=[
            hop("sb", 0, **{"in": ("in", 6), "out": ("out", 6)}),
            hop("split", 1, **{"in": ("in", 6)}),
        ],
        dsp_source={"device_id": "split", "port_id": "in", "socket": 6},
    )
    own = [
        hop("sb", 0, **{"in": ("in", 9), "out": ("out", 9)}),
        hop("split", 1, **{"in": ("in", 9), "out": ("out", 5)}),
    ]
    plan = ripple.plan(short, [row(2), row(3), row(4)], CHANNEL, ports, names, {"split": "split2"})
    assert sockets_of(plan["rows"][2])[-1] == ("split2", "in", 1)
    with pytest.raises(Refused, match="Ch 4's out on hop 2 is not stepped"):
        ripple.plan(
            short, [row(2), row(3), row(4, points=own)], CHANNEL, ports, names, {"split": "split2"}
        )


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        # rule 1: a hop without its input, a middle hop without its output
        (lambda t: t.points[1].pop("in_port"), "Split A has no exact input socket"),
        (lambda t: t.points[0].pop("out_port"), "SB1 has no exact output socket"),
        # rule 2: a one-socket port (a DI box), a port that does not exist, one port twice
        (
            lambda t: t.points[1].update(
                device_id="di", in_port="in", out_port="out", in_socket=1, out_socket=1
            ),
            "DI In has one socket",
        ),
        (lambda t: t.points[1].update(in_port="nope"), "has no port 'nope'"),
        (lambda t: t.points[1].update(device_id="sb"), "SB1 In is used twice"),
        # rule 7: a soft patch off the chain
        (lambda t: t.dsp_source.update(socket=5), "soft patch is not on its chain"),
        (lambda t: t.points.clear(), "it has no hops"),
    ],
)
def test_an_ambiguous_template_is_refused(change, reason):
    template = kick()
    change(template)
    with pytest.raises(Refused, match=reason):
        ripple.plan(template, [row(2)], CHANNEL, ports, names)


def test_the_last_hops_output_is_optional_and_stepped_when_set():
    template = kick()
    template.points[2].update(out_port="mix", out_socket=1)  # e.g. the desk's split thru
    plan = ripple.plan(template, [row(2)], CHANNEL, ports, names)
    assert ("desk", "out", 2) in sockets_of(plan["rows"][0])
    # with no soft patch at all, nothing is set on the rows (the sync derives it from the chain)
    template.dsp_source = None
    assert "dsp_source" not in ripple.plan(template, [row(2)], CHANNEL, ports, names)["rows"][0]


def test_rows_that_differ_come_before_or_twice_are_refused_with_every_reason():
    """Rules 3 and 4. A partial chain is a different shape too: it is never completed."""
    other = [hop("split", 0, **{"in": ("in", 2)}), hop("desk", 1, **{"in": ("in", 2)})]
    partial = [hop("sb", 0, **{"in": ("in", 2)})]
    with pytest.raises(Refused) as exc:
        ripple.plan(
            kick(),
            [row(2, points=other), row(3, points=partial), row(1), kick(), row(4), row(4)],
            CHANNEL,
            ports,
            names,
        )
    assert exc.value.reasons == [
        "Ch 1 comes before Ch 1 Kick: ripple patch steps forward only",
        "Ch 1 Kick is the row being copied",
        "Ch 2's chain runs through other devices than Ch 1 Kick's: clear it or patch it by hand",
        "Ch 3's chain runs through other devices than Ch 1 Kick's: clear it or patch it by hand",
        "Ch 4 is chosen twice",
    ]
    # a soft patch the template has no counterpart for would stay on the row's old socket
    template = kick(dsp_source=None)
    with pytest.raises(Refused, match="Ch 2 has a soft patch and Ch 1 Kick has none"):
        ripple.plan(
            template,
            [row(2, dsp_source={"device_id": "sb", "port_id": "in", "socket": 7})],
            CHANNEL,
            ports,
            names,
        )
    with pytest.raises(Refused, match="steps forward only"):
        ripple.plan(kick(), [Row("x", "Ch 0", 0, 1, [])], CHANNEL, ports, names)


def test_a_bus_steps_below_the_console_and_its_outputs_follow():
    """Rules 1, 5 and 7 for buses: the console root is not stepped, a hop fed by the console needs
    no input, a hop feeding another needs its output, and the endpoints follow their hop with the
    row's width (a stereo bus a pair, a mono bus one socket)."""
    points = [
        {"point_id": "root", "position": 0, "device_id": "desk"},
        {
            "point_id": "box",
            "position": 1,
            "device_id": "sb",
            "parent_id": "root",
            "out_port": "out",
            "out_socket": 9,
            "patch_label": "Out 9",
        },
        {
            "point_id": "amp",
            "position": 2,
            "device_id": "amp",
            "parent_id": "box",
            "in_port": "in",
            "in_socket": 1,
        },
    ]
    main = Row(
        "main",
        "Main",
        0,
        2,
        points,
        out_endpoints=[
            {
                "id": "ep",
                "refs": [{"device_id": "sb", "port_id": "out", "socket": s} for s in (9, 10)],
            }
        ],
    )
    fill = Row("fill", "Fill", 1, 2, [], out_endpoints=[{"id": "old", "refs": []}])
    sub = Row("sub", "Sub", 2, 1, [])
    plan = ripple.plan(main, [sub, fill], BUS, ports, names)
    assert [r["id"] for r in plan["rows"]] == ["fill", "sub"]
    fill_plan, sub_plan = plan["rows"]
    assert [h["sockets"] for h in fill_plan["hops"]] == [[11, 12], [3, 4]]
    assert [h["sockets"] for h in sub_plan["hops"]] == [[13], [5]]
    assert fill_plan["out_endpoints"] == [
        {
            "id": "old",
            "refs": [{"device_id": "sb", "port_id": "out", "socket": s} for s in (11, 12)],
        }
    ]
    assert [r["socket"] for r in sub_plan["out_endpoints"][0]["refs"]] == [13]
    # the copy keeps the branches on the copied ids, the root unstepped, the stale label cleared
    copy = fill_plan["points"]
    assert (
        copy[1]["parent_id"] == copy[0]["point_id"] and copy[2]["parent_id"] == copy[1]["point_id"]
    )
    assert "out_socket" not in copy[0] and copy[1]["patch_label"] == ""
    # the amp has 4 inputs, so Sub (on 5) does not fit
    assert plan["fits"] == 1
    assert [(o["label"], o["missing"]) for o in plan["overflow"]] == [("Amp In", 1)]

    # a hop below another hop needs its input; an endpoint off the chain is refused
    points[2].pop("in_port")
    with pytest.raises(Refused, match="Amp has no exact input socket"):
        ripple.plan(main, [fill], BUS, ports, names)
    points[2]["in_port"] = "in"
    # a row's own outputs are not dropped for a template that has none
    bare = Row("main", "Main", 0, 2, points)
    with pytest.raises(Refused, match="Fill has outputs and Main has none"):
        ripple.plan(
            bare, [Row("fill", "Fill", 1, 2, [], out_endpoints=[{"refs": []}])], BUS, ports, names
        )
    assert "out_endpoints" not in ripple.plan(bare, [sub], BUS, ports, names)["rows"][0]
    main.out_endpoints[0]["refs"][0]["socket"] = 5
    with pytest.raises(Refused, match="output is not on its chain"):
        ripple.plan(main, [fill], BUS, ports, names)


# --- the route ------------------------------------------------------------------------------


async def _kick(client, h):
    """A job whose Ch 1 Kick is patched mic -> AR2412 In 1 -> Out 1 -> AB168 In 1 (soft patch)."""
    job = await Job(client, h).setup()
    ch1, mic1 = await job.channel(1, "Kick")
    owner = {"kind": "channel", "id": ch1["id"]}
    for body in (
        {"src": {"device_id": mic1["id"], "port_id": "out-xlr3"}, "dst": job.ref(1)},
        {"src": job.ref(1, port="out-xlr3"), "dst": job.ref(1, box=job.box2)},
    ):
        res = await job.patch({**body, "owner": owner})
        assert res.status_code == 200, res.text
    return job, ch1


async def _ripple(job, body, move=False):
    return await job.client.post(
        f"{job.api}/channel-lists/{job.lst['id']}/ripple-patch",
        json=body,
        headers=job.h,
        params={"move": move},
    )


async def _hops(job, ch):
    attrs = (await job.node(ch["id"]))["attributes"]
    return [
        (p["device_id"], p.get("in_socket"), p.get("out_socket"))
        for p in sorted(attrs.get("points") or [], key=lambda p: p["position"])
    ], attrs.get("dsp_source")


@pytest.mark.asyncio
async def test_ripple_patch_dry_run_then_write(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job, ch1 = await _kick(client, auth_headers)
        ch2, mic2 = await job.channel(2, "Snare")
        ch3, _ = await job.channel(3, "Hat")
        # a monitor strip reading Snare's mic on AR2412 In 2 too: a split, not a taken socket
        mon, _ = await job.channel(4, "Snare mon", mic=False)
        node = await job.node(mon["id"])
        await client.patch(
            f"{job.api}/graph/devices/{mon['id']}",
            json={
                "attributes": {"source_device_id": mic2["id"]},
                "expected_revision": node["revision"],
            },
            headers=job.h,
        )
        res = await job.patch(
            {
                "src": {"device_id": mic2["id"], "port_id": "out-xlr3"},
                "dst": job.ref(2),
                "owner": {"kind": "channel", "id": mon["id"]},
            }
        )
        assert res.status_code == 200, res.text
        body = {"template_channel_id": ch1["id"], "channel_ids": [ch3["id"], ch2["id"]]}

        dry = await _ripple(job, {**body, "dry_run": True})
        assert dry.status_code == 200, dry.text
        plan = dry.json()
        assert plan["applied"] == 0 and plan["taken"] == [] and plan["fits"] == 2
        assert [[h["socket"] for h in r["hops"]] for r in plan["rows"]] == [[2, 2, 2], [3, 3, 3]]
        assert plan["rows"][0]["hops"][0]["device"] == "AR2412"
        # nothing was written
        assert (await _hops(job, ch2))[0] == []

        res = await _ripple(job, body)
        assert res.status_code == 200, res.text
        assert res.json()["applied"] == 2
        for ch, n in ((ch2, 2), (ch3, 3)):
            hops, dsp = await _hops(job, ch)
            assert hops == [(job.box["id"], n, n), (job.box2["id"], n, None)]
            assert dsp == job.ref(n, box=job.box2)
        # the split strip still reads In 2
        assert (await _hops(job, mon))[0] == [(job.box["id"], 2, None)]

        # a native stereo strip after Hat: L on odd In 5 (In 4 skipped), R on In 6. No point
        # records R, so Pad's mic on In 6 is found by the route itself
        keys, _ = await job.channel(5, "Keys")
        node = await job.node(keys["id"])
        res = await client.patch(
            f"{job.api}/graph/devices/{keys['id']}",
            json={"attributes": {"stereo": True}, "expected_revision": node["revision"]},
            headers=job.h,
        )
        assert res.status_code < 300, res.text
        pad, mic6 = await job.channel(6, "Pad")
        res = await job.patch(
            {
                "src": {"device_id": mic6["id"], "port_id": "out-xlr3"},
                "dst": job.ref(6),
                "owner": {"kind": "channel", "id": pad["id"]},
            }
        )
        assert res.status_code == 200, res.text
        stereo = {"template_channel_id": ch3["id"], "channel_ids": [keys["id"]]}
        plan = (await _ripple(job, {**stereo, "dry_run": True})).json()
        assert plan["rows"][0]["hops"][0]["sockets"] == [5, 6]
        assert plan["rows"][0]["gaps"][0]["socket"] == 4
        assert [(t["socket"]["socket"], t["occupant"]["label"]) for t in plan["taken"]] == [
            (6, "Ch 6 Pad")
        ]
        assert (await _ripple(job, stereo)).status_code == 409
        assert (await _ripple(job, stereo, move=True)).status_code == 200
        assert (await _hops(job, keys))[0][0] == (job.box["id"], 5, 5)
        assert (await _hops(job, pad))[0] == [(job.box["id"], None, None)]

        # refusals come back with every reason
        bad = await _ripple(job, {"template_channel_id": ch3["id"], "channel_ids": [ch1["id"]]})
        assert bad.status_code == 422
        assert bad.json()["detail"]["code"] == "ripple_refused"
        assert any("steps forward only" in r for r in bad.json()["detail"]["reasons"])


@pytest.mark.asyncio
async def test_ripple_patch_taken_sockets_and_out_of_sockets(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job, ch1 = await _kick(client, auth_headers)
        ch2, _ = await job.channel(2, "Snare")
        ch3, _ = await job.channel(3, "Hat")
        # Ch 9 Vox has its own mic on AR2412 In 3: Hat would land on it
        vox, mic9 = await job.channel(9, "Vox")
        res = await job.patch(
            {
                "src": {"device_id": mic9["id"], "port_id": "out-xlr3"},
                "dst": job.ref(3),
                "owner": {"kind": "channel", "id": vox["id"]},
            }
        )
        assert res.status_code == 200, res.text
        body = {"template_channel_id": ch1["id"], "channel_ids": [ch2["id"], ch3["id"]]}

        dry = (await _ripple(job, {**body, "dry_run": True})).json()
        assert [(t["label"], t["occupant"]["label"]) for t in dry["taken"]] == [
            ("AR2412 XLR3 in socket 3", "Ch 9 Vox")
        ]
        taken = await _ripple(job, body)
        assert taken.status_code == 409
        assert taken.json()["detail"]["code"] == "socket_in_use"
        assert (await _hops(job, ch2))[0] == []  # all or nothing
        moved = await _ripple(job, body, move=True)
        assert moved.status_code == 200, moved.text
        assert (await _hops(job, ch3))[0][0] == (job.box["id"], 3, 3)
        assert (await _hops(job, vox))[0] == [(job.box["id"], None, None)]

        # out of sockets: Kick moved to In 23 / Out 23 / AB168 In 23 leaves room for one row
        owner = {"kind": "channel", "id": ch1["id"]}
        for src, dst in (
            ({"device_id": (await _mic_of(job, ch1)), "port_id": "out-xlr3"}, job.ref(23)),
            (job.ref(23, port="out-xlr3"), job.ref(23, box=job.box2)),
        ):
            res = await job.patch({"src": src, "dst": dst, "owner": owner})
            assert res.status_code == 200, res.text
        short = await _ripple(job, body)
        assert short.status_code == 409
        detail = short.json()["detail"]
        assert detail["code"] == "ripple_overflow" and detail["fits"] == 1
        assert {o["missing"] for o in detail["overflow"]} == {1}
        fit = await _ripple(job, {**body, "fit_only": True})
        assert fit.status_code == 200, fit.text
        assert fit.json()["applied"] == 1
        assert (await _hops(job, ch2))[0][0] == (job.box["id"], 24, 24)
        assert (await _hops(job, ch3))[0][0] == (job.box["id"], 3, 3)  # left as it was

        # #332: Tom runs out on both boxes. Another AR2412 alone does not help (AB168 is full
        # too); another of each, wired like the originals, does, and Tom lands on their socket 1
        tom, _ = await job.channel(10, "Tom")
        body = {"template_channel_id": ch1["id"], "channel_ids": [ch2["id"], tom["id"]]}
        one = await _ripple(job, {**body, "dry_run": True, "similar_device_ids": [job.box["id"]]})
        assert one.status_code == 200, one.text
        assert one.json()["fits"] == 1
        assert [o["label"] for o in one.json()["overflow"]] == ["AB168 XLR3 in"]
        both = {**body, "similar_device_ids": [job.box["id"], job.box2["id"]]}
        dry = await _ripple(job, {**both, "dry_run": True})
        assert dry.status_code == 200, dry.text
        plan = dry.json()
        assert plan["fits"] == 2 and plan["overflow"] == [] and plan["taken"] == []
        assert sorted(d["name"] for d in plan["similar"]) == ["AB168 (2)", "AR2412 (2)"]
        # the multicore between the boxes is drawn again, between the new ones
        assert {(c["from"], c["to"]) for d in plan["similar"] for c in d["cables"]} == {
            ("AR2412 (2) XLR3 out", "AB168 (2) XLR3 in")
        }
        assert {d["name"] for d in (await job.graph())["devices"]} >= {"AR2412", "AB168"}
        assert "AR2412 (2)" not in {d["name"] for d in (await job.graph())["devices"]}  # dry run
        res = await _ripple(job, both)
        assert res.status_code == 200, res.text
        graph = await job.graph()
        new = {d["name"]: d for d in graph["devices"] if d["name"].endswith("(2)")}
        assert set(new) == {"AR2412 (2)", "AB168 (2)"}
        box3, box4 = new["AR2412 (2)"], new["AB168 (2)"]
        assert box3["ports"] == (await job.node(job.box["id"]))["ports"]  # the same model
        assert any(
            e["src_device_id"] == box3["id"] and e["dst_device_id"] == box4["id"]
            for e in graph["edges"]
        )
        hops, dsp = await _hops(job, tom)
        assert hops == [(box3["id"], 1, 1), (box4["id"], 1, None)]
        assert dsp == {"device_id": box4["id"], "port_id": "in-xlr3", "socket": 1}
        # a device the ripple does not run out on gets no copy
        only = {"template_channel_id": ch1["id"], "channel_ids": [ch2["id"]]}
        bad = await _ripple(job, {**only, "dry_run": True, "similar_device_ids": [job.box["id"]]})
        assert bad.status_code == 422 and "runs out" in bad.json()["detail"]["message"]


async def _mic_of(job, ch):
    return (await job.node(ch["id"]))["attributes"]["source_device_id"]


@pytest.mark.asyncio
async def test_ripple_patch_steps_a_stereo_bus_and_its_outputs(auth_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        job = await Job(client, auth_headers).setup()
        lst = job.lst["id"]
        main = await job.post(f"channel-lists/{lst}/outputs", {"name": "Main", "mode": "stereo"})
        fill = await job.post(f"channel-lists/{lst}/outputs", {"name": "Fill", "mode": "stereo"})
        mon = await job.post(f"channel-lists/{lst}/outputs", {"name": "Mon 1"})
        res = await client.put(
            f"{job.api}/outputs/{main['id']}/soft-patch",
            json=job.ref(9, port="out-xlr3"),
            headers=job.h,
        )
        assert res.status_code == 200, res.text
        res = await _ripple(
            job, {"template_bus_id": main["id"], "bus_ids": [fill["id"], mon["id"]]}
        )
        assert res.status_code == 200, res.text
        assert res.json()["applied"] == 2
        for bus, sockets in ((fill, [11, 12]), (mon, [13])):
            attrs = (await job.node(bus["id"]))["attributes"]
            assert [r["socket"] for r in attrs["out_endpoints"][0]["refs"]] == sockets
            hop = next(p for p in attrs["points"] if p["device_id"] == job.box["id"])
            assert hop["out_socket"] == sockets[0]
