"""Moving channels to other numbers (issue #322): the planner's rules and the endpoint."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.domains.audio.channel_move import MoveError, Strip, fixed_numbers, plan_move
from app.main import app

BASE = "/api/v1"


def _strips(count: int, **extra) -> list[Strip]:
    strips = [Strip(id=f"c{n}", number=n, name=f"In {n}") for n in range(1, count + 1)]
    for n, partner in extra.get("pairs", {}).items():
        strips[n - 1] = Strip(f"c{n}", n, f"In {n}", stereo=True, stereo_channel=partner)
        strips[partner - 1] = Strip(f"c{partner}", partner, f"In {partner}", True, n)
    return strips


def _order(strips: list[Strip], plan) -> list[str]:
    """The channel ids in their new number order."""
    numbers = {s.id: plan.numbers.get(s.id, s.number) for s in strips}
    return sorted(numbers, key=numbers.get)


def test_one_channel_moves_and_only_the_channels_in_between_shift():
    strips = _strips(10)
    down = plan_move(strips, ["c3"], 7)
    # 4-7 move up one place to close the gap, 3 lands on 7, the rest keep their numbers
    assert down.numbers == {"c3": 7, "c4": 3, "c5": 4, "c6": 5, "c7": 6}
    assert down.start == 7
    up = plan_move(strips, ["c8"], 2)
    assert up.numbers == {"c8": 2, "c2": 3, "c3": 4, "c4": 5, "c5": 6, "c6": 7, "c7": 8}
    # moving past the end makes the list longer only by what the moved channel needs
    assert plan_move(strips, ["c1"], 12).numbers["c1"] == 12


def test_a_bulk_move_packs_spread_out_channels_into_one_block_in_their_order():
    strips = _strips(30)
    plan = plan_move(strips, ["c9", "c3", "c7"], 20)
    assert (plan.numbers["c3"], plan.numbers["c7"], plan.numbers["c9"]) == (20, 21, 22)
    order = _order(strips, plan)
    # the others closed up behind them and the ones after 22 never moved
    assert order[:19] == ["c1", "c2", "c4", "c5", "c6", "c8", *[f"c{n}" for n in range(10, 23)]]
    assert all(f"c{n}" not in plan.numbers for n in range(23, 31))


def test_gaps_shift_along_with_the_channels():
    strips = [Strip("a", 1), Strip("b", 2), Strip("c", 5)]  # 3 and 4 left empty on purpose
    plan = plan_move(strips, ["a"], 4)
    # the empty 3/4 move up to 2/3, so "c" keeps its number and "a" lands in the old gap
    assert plan.numbers == {"a": 4, "b": 1}


def test_built_in_stereo_inputs_stay_put_and_nothing_lands_on_them():
    # a GLD-80: 44 mono, ST 1 = 45/46, ST 2 = 47/48, then a few extra rows past them
    strips = [Strip(f"c{n}", n) for n in range(1, 45)]
    strips += [Strip("st1", 45, "ST 1", stereo=True), Strip("st2", 47, "ST 2", stereo=True)]
    strips += [Strip("c49", 49), Strip("c50", 50)]
    fixed = fixed_numbers(strips, mono=44, native_stereo=2)
    assert fixed == {45, 46, 47, 48}
    plan = plan_move(strips, ["c50"], 10, fixed=fixed)
    # 10..44 shift down one, 44 skips over the stereo inputs to 49, 49 goes to 50
    assert plan.numbers["c50"] == 10 and plan.numbers["c44"] == 49 and plan.numbers["c49"] == 50
    assert "st1" not in plan.numbers and "st2" not in plan.numbers
    with pytest.raises(MoveError, match="built-in stereo input"):
        plan_move(strips, ["c3"], 46, fixed=fixed)
    with pytest.raises(MoveError, match="keeps its place"):
        plan_move(strips, ["st1"], 1, fixed=fixed)


def test_a_stereo_pair_moves_together_and_stays_on_odd_even():
    # 3/4 is a pair; selecting one leg moves both
    strips = _strips(10, pairs={3: 4})
    plan = plan_move(strips, ["c4"], 7)
    assert (plan.numbers["c3"], plan.numbers["c4"]) == (7, 8)
    assert plan.partners == {"c3": 8, "c4": 7}
    assert plan.gaps == []
    # a target of 6 would put the pair on 6/7: it is kept on 7/8 with one empty slot in front
    gap = plan_move(strips, ["c3"], 6)
    assert (gap.numbers["c3"], gap.numbers["c4"]) == (7, 8)
    assert gap.gaps == ["In 3/In 4"] and gap.start == 7
    # dropped onto the right leg of a pair that stays (6 onto Ch 4): it lands after the pair,
    # never on top of its right leg (release review)
    after = plan_move(strips, ["c6"], 4)
    numbers = {s.id: after.numbers.get(s.id, s.number) for s in strips}
    assert (numbers["c3"], numbers["c4"], numbers["c6"], numbers["c5"]) == (3, 4, 5, 6)
    assert len(set(numbers.values())) == len(numbers)


def test_a_mono_move_past_a_pair_keeps_the_pair_on_odd_even():
    # Ch 1 to 6 would shift the pair 5/6 up to 4/5. It stays on odd/even (5/6) behind a gap, so
    # Ch 1 lands one later (7) and, with no empty number to use up, the rest shifts one along.
    strips = _strips(8, pairs={5: 6})
    plan = plan_move(strips, ["c1"], 6)
    numbers = {s.id: plan.numbers.get(s.id, s.number) for s in strips}
    assert (numbers["c5"], numbers["c6"]) == (5, 6)
    assert (numbers["c2"], numbers["c3"], numbers["c4"]) == (1, 2, 3)
    assert (numbers["c1"], numbers["c7"], numbers["c8"]) == (7, 8, 9)
    assert plan.gaps == ["In 5/In 6"] and plan.start == 7
    # with an empty number further down, that gap is used up and nothing after it moves
    spaced = [*strips, Strip("c10", 10, "In 10")]  # 9 is empty
    plan = plan_move(spaced, ["c1"], 6)
    assert plan.numbers.get("c10") is None and plan.numbers["c8"] == 9


def test_a_pair_may_not_go_past_the_consoles_mono_inputs():
    strips = _strips(12, pairs={1: 2})
    with pytest.raises(MoveError, match="beyond the console"):
        plan_move(strips, ["c1"], 11, input_limit=10)


def test_no_channel_is_pushed_past_the_consoles_last_input():
    # A full 10-input desk: Ch 1 to 6 needs a gap in front of the pair 5/6 and there is no empty
    # number to use up, so Ch 10 would be pushed to 11, an input the desk does not have.
    strips = _strips(10, pairs={5: 6})
    with pytest.raises(MoveError, match="pushed to Ch 11, past the console's last input"):
        plan_move(strips, ["c1"], 6, input_limit=10)
    # the same move fits once a number is free further down
    plan = plan_move([s for s in strips if s.id != "c9"], ["c1"], 6, input_limit=10)
    assert plan.numbers["c8"] == 9 and "c10" not in plan.numbers
    # a list that already runs past the desk (made before the console was picked) can still be
    # reordered below that point: only being pushed *up* past the limit is refused
    plan = plan_move(_strips(12), ["c1"], 3, input_limit=10)
    assert plan.numbers == {"c2": 1, "c3": 2, "c1": 3}


def test_two_channels_on_one_number_are_refused():
    strips = [*_strips(3), Strip("dup", 2, "Spare")]
    with pytest.raises(MoveError, match="Ch 2 is used by both In 2 and Spare"):
        plan_move(strips, ["c1"], 3)


def test_a_loose_stereo_pointer_follows_its_partners_new_number():
    # Ch 3 and Ch 7 point at each other but are not adjacent (older data): they move as mono
    # channels, and each pointer is rewritten to the other's new number so it stays true.
    strips = _strips(10)
    strips[2] = Strip("c3", 3, "Keys L", stereo=True, stereo_channel=7)
    strips[6] = Strip("c7", 7, "Keys R", stereo=True, stereo_channel=3)
    plan = plan_move(strips, ["c1"], 10)
    assert (plan.numbers["c3"], plan.numbers["c7"]) == (2, 6)
    assert plan.partners == {"c3": 6, "c7": 2}


def test_the_plan_names_the_moved_block_apart_from_the_channels_that_shift():
    # picking one leg of a pair moves both: both are in ``moved``, the shifted channels are not
    plan = plan_move(_strips(8, pairs={5: 6}), ["c5"], 1)
    assert plan.moved == ["c5", "c6"]
    assert set(plan.numbers) - set(plan.moved) == {"c1", "c2", "c3", "c4"}


def test_refusals_explain_themselves():
    strips = _strips(4)
    with pytest.raises(MoveError, match="Pick the channels"):
        plan_move(strips, [], 2)
    with pytest.raises(MoveError, match="no longer in this list"):
        plan_move(strips, ["nope"], 2)
    with pytest.raises(MoveError, match="start at 1"):
        plan_move(strips, ["c1"], 0)


@pytest.mark.asyncio
async def test_the_move_endpoint_previews_applies_and_keeps_links(auth_headers):
    """Dry run changes nothing; the real move renumbers, rewrites a pair's partner numbers and
    keeps the plot item linked to the same channel (it is the same row with a new number)."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h = auth_headers
        job = (await client.post(f"{BASE}/jobs", json={"title": "Move"}, headers=h)).json()["id"]
        lst = (
            await client.post(f"{BASE}/jobs/{job}/channel-lists", json={"name": "FOH"}, headers=h)
        ).json()
        ids = {}
        for n, label in enumerate(["Kick", "Snare", "Keys L", "Keys R", "Vox", "Gtr"], start=1):
            ch = await client.post(
                f"{BASE}/jobs/{job}/channel-lists/{lst['id']}/channels",
                json={"channel_number": n, "source_label": label},
                headers=h,
            )
            ids[label] = ch.json()["id"]
        linked = await client.post(
            f"{BASE}/jobs/{job}/channel-lists/{lst['id']}/console/link",
            json={"primary_channel_id": ids["Keys L"]},
            headers=h,
        )
        assert linked.status_code == 200, linked.text
        await client.post(
            f"{BASE}/jobs/{job}/plot-elements",
            json={"element_type": "microphone", "label": "Vox", "linked_channel_id": ids["Vox"]},
            headers=h,
        )
        url = f"{BASE}/jobs/{job}/channel-lists/{lst['id']}/channels/move"

        def numbers(rows):
            return {c["source_label"]: c["channel_number"] for c in rows[0]["channels"]}

        before = numbers((await client.get(f"{BASE}/jobs/{job}/channel-lists", headers=h)).json())
        preview = await client.post(
            url, json={"channel_ids": [ids["Vox"]], "to": 1, "dry_run": True}, headers=h
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["applied"] is False
        # Vox to 1 pushes Keys to 4/5: the pair keeps 5/6 behind a gap instead
        assert preview.json()["gaps"] == ["Keys L/Keys R"]
        assert preview.json()["moved"] == [ids["Vox"]]
        rows = (await client.get(f"{BASE}/jobs/{job}/channel-lists", headers=h)).json()
        assert numbers(rows) == before

        moved = await client.post(url, json={"channel_ids": [ids["Vox"]], "to": 1}, headers=h)
        assert moved.status_code == 200, moved.text
        rows = (await client.get(f"{BASE}/jobs/{job}/channel-lists", headers=h)).json()
        assert numbers(rows) == {
            "Vox": 1,
            "Kick": 2,
            "Snare": 3,
            "Keys L": 5,
            "Keys R": 6,
            "Gtr": 7,
        }
        channels = {c["source_label"]: c for c in rows[0]["channels"]}
        assert channels["Keys L"]["stereo_channel"] == 6
        assert channels["Keys R"]["stereo_channel"] == 5
        assert channels["Keys L"]["stereo_link_role"] == "primary"
        element = (await client.get(f"{BASE}/jobs/{job}/plot-elements", headers=h)).json()[0]
        assert element["linked_channel_id"] == ids["Vox"]

        refused = await client.post(url, json={"channel_ids": [ids["Kick"]], "to": 0}, headers=h)
        assert refused.status_code == 422  # the schema: numbers start at 1
