"""Report context for the mic plan report: who is on which mic in each song, what changes hands
between songs, and the channel patch of the mics in use.

Nothing here decides anything: it re-presents the *accepted* mic plan exactly as the crew's Mic
plan tab and Link read it. The per-song table comes from ``micplan.service.live_payload`` and the
hand-overs from ``micplan.live.song_changes`` (the same function that fills Ontime's ``Mikbyten``
field), so the printed sheet can never disagree with the console or the crew view.

Mic plans belong to a job (one per channel list), so a venue has none and gets empty tables.
"""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audio.wwb import wireless_frequency_summary
from app.domains.graph import audio_native
from app.domains.graph.readers import channel_view
from app.domains.micplan import service as micplan_service
from app.domains.micplan.live import song_changes
from app.domains.micplan.models import MicPlan
from app.domains.reports.context import JobOrVenue, load_subject


def _wireless(channel_node: Any) -> tuple[str, str]:
    """``(pack, frequency)`` of a channel, either blank for a wired mic."""
    view = channel_view(channel_node)
    return (
        view.wireless_pack or "",
        wireless_frequency_summary(
            view.wireless_frequency_mhz, view.wireless_group, view.wireless_channel
        ),
    )


async def mic_plan_rows(db: AsyncSession, job_id: Any) -> dict[str, list[dict]]:
    """``{"mic_songs", "mic_changes", "mic_patch"}`` rows for every accepted plan of a job.

    Only an accepted plan is "the plan" (a pending suggestion is nobody's mic), mirroring
    ``crew_plan``. Plans whose channel list is gone are skipped, as there is nothing to print.
    """
    rows = (
        await db.scalars(select(MicPlan).where(MicPlan.job_id == job_id).order_by(MicPlan.list_id))
    ).all()
    out: dict[str, list[dict]] = {"mic_songs": [], "mic_changes": [], "mic_patch": []}
    for row in rows:
        try:
            channels = await micplan_service.load_channels(db, row.job_id, row.list_id)
        except HTTPException:
            continue
        own: dict[str, set[int]] = {}
        payload = micplan_service.live_payload(row, channels, own_out=own)
        if not payload["enabled"]:
            continue
        container = await audio_native.find_node(db, audio_native.LIST, row.list_id, row.job_id)
        list_name = container.name if container is not None else ""
        by_number = {c.number: c for c in channels}
        label_of = {c.number: c.label for c in channels}
        table = payload["songs"]
        songs = micplan_service.parsed_from_snapshot(row.snapshot or {}).songs
        changes = song_changes([s.event_id for s in songs], table, label_of, own)

        # The mic-change rule is the one every view shares (see ``micplan.live._changes``):
        # handovers and idle pickups count, own/role mics never do. The Overview agrees, first
        # song included (its mics are pickups from idle, a blank from_person here).
        used: set[int] = set()
        previous: dict[int, str] = {}
        previous_own: set[int] = set()
        for song in songs:
            entries = table.get(song.event_id, [])
            for entry in entries:
                number = entry["channel_number"]
                used.add(number)
                channel = by_number.get(number)
                pack, frequency = _wireless(channel.node) if channel else ("", "")
                out["mic_songs"].append(
                    {
                        "list_name": list_name,
                        "song": song.title,
                        "cue": song.cue,
                        "person": entry["name"],
                        "mic": label_of.get(number, f"Ch {number}"),
                        "channel_number": number,
                        "wireless_pack": pack,
                        "wireless_frequency": frequency,
                    }
                )
            for change in changes.get(song.event_id, []):
                out["mic_changes"].append(
                    {
                        "list_name": list_name,
                        "song": song.title,
                        "mic": change["label"],
                        "channel_number": change["number"],
                        "from_person": change["from"] or "",
                        "to_person": change["to"],
                    }
                )
            # A mic that goes idle is the "person leaves" half of a changeover. ``song_changes``
            # only lists mics that gain someone (what the crew hands over), so those are added
            # here from the same table. An own/role mic stays where it is and is never listed:
            # ``own`` is per song and only holds mics that are *in* that song, so whether the mic
            # going idle was own has to be read from the PREVIOUS song's set.
            now = {e["channel_number"]: e["name"] for e in entries}
            for number, name in sorted(previous.items()):
                if number not in now and number not in previous_own:
                    out["mic_changes"].append(
                        {
                            "list_name": list_name,
                            "song": song.title,
                            "mic": label_of.get(number, f"Ch {number}"),
                            "channel_number": number,
                            "from_person": name,
                            "to_person": "",
                        }
                    )
            previous = now
            previous_own = own.get(song.event_id, set())

        for number in sorted(used):
            channel = by_number.get(number)
            if channel is None:
                continue
            view = channel_view(channel.node)
            out["mic_patch"].append(
                {
                    "list_name": list_name,
                    "channel_number": number,
                    "source": view.device or view.input_type or "",
                    "source_label": channel.label,
                }
            )
    return out


async def mic_plan_context(db: AsyncSession, context: JobOrVenue) -> dict:
    job = await load_subject(db, context)
    if not context.is_job:
        return {"job": job, "mic_songs": [], "mic_changes": [], "mic_patch": []}
    return {"job": job, **await mic_plan_rows(db, context.id)}
