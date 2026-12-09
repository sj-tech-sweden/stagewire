import pytest
from audio_seed import seed_channel, seed_device, seed_list, seed_output, seed_point

from app.core import db as db_mod
from app.domains.audio.models import ProductionJob
from app.domains.graph import plot_native
from app.domains.reports import registry

BASE = "/api/v1"


async def _seed():
    async with db_mod.SessionLocal() as db:
        job = ProductionJob(title="Report parity")
        db.add(job)
        await db.flush()
        stagebox = await seed_device(db, job.id, name="Stagebox", device_type="analog_stagebox")
        desk = await seed_device(db, job.id, name="Desk", device_type="mixer")
        amp = await seed_device(db, job.id, name="Amp", device_type="amp")
        spk = await seed_device(db, job.id, name="Wedge", device_type="monitor")
        await db.commit()
        first = await seed_list(db, job.id, name="FOH", position=0)
        second = await seed_list(db, job.id, name="Monitors", position=1)
        chans = []
        for lst, number, label, extra in (
            (first, 2, "Snare", {"input_type": "microphone", "stand_type": "Clip", "notes": "top"}),
            (
                first,
                1,
                "Vox",
                {
                    "input_type": "wireless",
                    "device": "SM58",
                    "performer_name": "Alex",
                    "wireless_pack": "Pack 4",
                    "wireless_frequency_mhz": 518.1,
                    "wireless_group": "G50",
                    "wireless_channel": "12",
                    "phantom_power": True,
                },
            ),
            (second, 1, "Keys", {"input_type": "di", "instrument_group": "keys"}),
        ):
            ch = await seed_channel(db, lst, channel_number=number, source_label=label, **extra)
            chans.append(ch)
            hops = [
                (stagebox, "analog_stagebox", "In 3", "XLR", "box note"),
                (stagebox, "analog_stagebox", "Out 9", "", ""),
                (desk, "mixer", f"Ch {number}", "Dante", ""),
            ]
            for position, (dev, kind, label_, conn, note) in enumerate(hops):
                await seed_point(
                    db,
                    ch,
                    position=position,
                    point_type=kind,
                    device_id=dev.id,
                    patch_label=label_,
                    connector=conn,
                    notes=note,
                )
        out = await seed_output(db, first, name="Mon 1", position=0, notes="wedge mix")
        await seed_point(
            db,
            out,
            position=0,
            point_type="mixer",
            device_id=desk.id,
            patch_label="Aux 1",
            connector="Dante",
            bus_connector="aux",
        )
        await seed_point(
            db,
            out,
            position=1,
            point_type="amp",
            device_id=amp.id,
            patch_label="In A",
            connector="XLR",
            notes="amp note",
        )
        await seed_point(
            db,
            out,
            position=2,
            point_type="monitor",
            device_id=spk.id,
            patch_label="",
            connector="speakon",
        )
        await plot_native.create_element(
            db,
            job.id,
            {
                "element_type": "performer",
                "label": "Alex on stage",
                "linked_channel_id": chans[1].id,
            },
        )
        await db.commit()
        return job.id


@pytest.mark.asyncio
async def test_report_contexts_read_the_channel_lists_from_the_graph(auth_headers):
    job_id = await _seed()
    async with db_mod.SessionLocal() as db:
        channels = await registry._channel_list_context(db, job_id)
        sheets = await registry._patch_sheet_context(db, job_id)

    assert [r["source_label"] for r in channels["channels"]] == ["Vox", "Snare", "Keys"]
    assert any(r["performer_name"] == "Alex on stage" for r in channels["channels"])

    view = sheets["patchpoint_sheets"]
    assert [s["name"] for s in view] == ["Amp", "Desk", "Stagebox", "Wedge"]
    desk_rows = next(s for s in view if s["name"] == "Desk")["rows"]
    assert {r["direction"] for r in desk_rows} == {"In", "Out"}

    # "From → to" reads in signal order (#263, section 8): an input runs from the hop's device to
    # the console, an output from the console to the hop's device; the console's own sheet prints
    # only its end
    def assignments(name, direction):
        rows = next(s for s in view if s["name"] == name)["rows"]
        return {r["patch_assignment"] for r in rows if r["direction"] == direction}

    assert "Stagebox → Desk Ch 1" in assignments("Stagebox", "In")
    assert assignments("Amp", "Out") == {"Desk Aux 1 → Amp"}
    assert assignments("Wedge", "Out") == {"Desk Aux 1 → Wedge"}
    assert "Desk Ch 2" in assignments("Desk", "In")
    assert assignments("Desk", "Out") == {"Desk Aux 1"}
