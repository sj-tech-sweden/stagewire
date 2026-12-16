"""#401: the edges a job's saves leave behind equal a rebuild from scratch, in every domain.

Each step below is a write the way a request makes it: the session carries the job id, so its
commit derives the job's edges in the same transaction (``graph/derive.py``). After every step
the parity check reads the job back in another session and asserts:

- a second derive changes nothing (the saved state is already derived), and
- deleting every derived edge and deriving again gives the same edges (same endpoints, ports,
  signal, phase and attributes), so nothing an earlier save drew is left over or missing.

The check rolls back, so it never changes what the next step sees. Any speed-up of the derive
(sharing reads, skipping unchanged rows, scoping it to changed nodes) must keep this passing.
"""

import json
import uuid

import pytest
from audio_seed import seed_channel, seed_device, seed_list, seed_output, seed_point
from sqlalchemy import select

from app.core import db as db_mod
from app.domains.audio.models import ProductionJob
from app.domains.graph import audio_native, devices_native, plot_native, power_native
from app.domains.graph.backfill import derive_job_edges
from app.domains.graph.models import ConnectionEdge

pytestmark = pytest.mark.asyncio


def _canon(edge: ConnectionEdge) -> str:
    return json.dumps(
        [
            edge.signal,
            str(edge.src_device_id),
            edge.src_port,
            str(edge.dst_device_id),
            edge.dst_port,
            edge.phase,
            edge.attributes or {},
        ],
        sort_keys=True,
        default=str,
    )


async def _edges(db, job_id) -> list[str]:
    rows = await db.scalars(select(ConnectionEdge).where(ConnectionEdge.job_id == job_id))
    return sorted(_canon(e) for e in rows.all())


async def assert_parity(job_id: uuid.UUID) -> None:
    async with db_mod.SessionLocal() as db:
        saved = await _edges(db, job_id)
        again = await derive_job_edges(db, job_id)
        assert not again.changed_edges and not again.removed_edges, (
            "a second derive changed edges the save had already derived"
        )
        for edge in (
            await db.scalars(select(ConnectionEdge).where(ConnectionEdge.job_id == job_id))
        ).all():
            if (edge.attributes or {}).get("legacy_ref"):
                await db.delete(edge)
        await db.flush()
        await derive_job_edges(db, job_id)
        await db.flush()
        assert await _edges(db, job_id) == saved
        await db.rollback()


async def _signals(job_id) -> set[str]:
    """The signals of the job's derived edges, to check the steps really draw each domain."""
    async with db_mod.SessionLocal() as db:
        rows = await db.scalars(select(ConnectionEdge).where(ConnectionEdge.job_id == job_id))
        return {e.signal for e in rows.all() if (e.attributes or {}).get("legacy_ref")}


class _Save:
    """A session that commits like a job write's request session (it derives)."""

    def __init__(self, job_id: uuid.UUID) -> None:
        self.job_id = job_id

    async def __aenter__(self):
        self.db = db_mod.SessionLocal()
        self.db.info["derive_job"] = self.job_id
        return self.db

    async def __aexit__(self, *exc) -> None:
        if exc[0] is None:
            await self.db.commit()
        await self.db.close()
        if exc[0] is None:
            await assert_parity(self.job_id)


async def test_saves_in_every_domain_leave_the_edges_a_rebuild_would_draw():
    async with db_mod.SessionLocal() as db:
        job = ProductionJob(title="Parity")
        db.add(job)
        await db.commit()
    job_id = job.id

    # gear and power
    async with _Save(job_id) as db:
        box = await seed_device(db, job_id, name="Stagebox", device_type="analog_stagebox")
        desk = await seed_device(db, job_id, name="Desk", device_type="mixer")
        amp = await seed_device(db, job_id, name="Amp", device_type="amplifier")
    async with _Save(job_id) as db:
        main = await power_native.create_node(db, job_id, {"kind": "source", "name": "Mains"})
        distro = await power_native.create_node(
            db, job_id, {"kind": "distro", "name": "Distro", "parent_id": main.id, "phase": "L2"}
        )
    async with _Save(job_id) as db:  # plug a device in, then move it to another feeder
        await devices_native.update_device(
            db, desk.id, {"power_node_id": distro.id, "power_connector": "schuko"}, job_id
        )
    async with _Save(job_id) as db:
        await devices_native.update_device(db, desk.id, {"power_node_id": main.id}, job_id)
    assert "power" in await _signals(job_id)

    # the audio patch
    async with _Save(job_id) as db:
        lst = await seed_list(db, job_id, name="FOH")
        kick = await seed_channel(db, lst, channel_number=1, source_label="Kick")
        snare = await seed_channel(db, lst, channel_number=2, source_label="Snare")
        for ch, socket in ((kick, "1"), (snare, "2")):
            await seed_point(db, ch, position=0, device_id=box.id, connector=socket)
            await seed_point(db, ch, position=1, device_id=desk.id)
        out = await seed_output(db, lst, output_number=1, name="Main L")
        await seed_point(db, out, position=0, device_id=desk.id)
        out_amp = await seed_point(db, out, position=1, device_id=amp.id)
    async with _Save(job_id) as db:  # move a hop to another socket, then drop one
        await audio_native.update_channel(db, snare.id, {"source_label": "Snare Top"}, job_id)
        await audio_native.delete_point(db, audio_native.OUTPUT, out.id, out_amp.id)

    # plot links
    async with _Save(job_id) as db:
        element = await plot_native.create_element(
            db,
            job_id,
            {
                "element_type": "mic",
                "linked_channel_ids": [str(kick.id), str(snare.id)],
                "linked_device_id": str(box.id),
            },
        )
    assert {"audio", "link"} <= await _signals(job_id)
    async with _Save(job_id) as db:  # a deleted channel takes its link with it
        await audio_native.delete_channel(db, kick.id, job_id)
    async with _Save(job_id) as db:
        await plot_native.update_element(
            db, job_id, element.id, {"linked_channel_ids": [], "linked_device_id": None}
        )

    # unplugging and deleting
    async with _Save(job_id) as db:
        await devices_native.update_device(db, desk.id, {"power_node_id": None}, job_id)
    async with _Save(job_id) as db:
        await power_native.delete_node(db, job_id, distro.id)
    async with _Save(job_id) as db:
        await devices_native.delete_device(db, amp.id, job_id)
