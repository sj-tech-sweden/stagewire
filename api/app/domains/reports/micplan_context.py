"""Report context for the mic plan report: who is on which mic in each song, what changes hands
between songs, and the channel patch of the mics in use.

Nothing here decides anything: it re-presents the *accepted* mic plan exactly as the crew's Mic
plan tab and Link read it. The per-song table comes from ``micplan.service.live_payload`` and the
hand-overs from ``micplan.live.song_changes`` (the same function that fills Ontime's ``Mikbyten``
field), so the printed sheet can never disagree with the console or the crew view.

Mic plans belong to a job (one per channel list), so a venue has none and gets empty tables.
"""

import asyncio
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

# Prefix of a matrix cell whose mic is handed over or picked up before the song. Plain WinAnsi so
# the PDF's built-in Helvetica can print it (an arrow glyph would not); the report text explains it.
CHANGE_MARK = "»"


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
    out: dict[str, list[dict]] = {
        "mic_songs": [],
        "mic_changes": [],
        "mic_patch": [],
        "mic_matrix": [],
        "mic_pool": [],
    }
    # The matrix has one column per mic, which only the data knows: ``mic_matrix__columns`` is the
    # ``[{"key", "label"}]`` list ``render._report_table_html`` uses instead of the static ones.
    # Keyed by channel number; with several plans the first label seen for a number wins.
    matrix_columns: dict[int, str] = {}
    many = len(rows) > 1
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
        config = micplan_service.config_of(row)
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
        matrix_rows: list[dict[str, Any]] = []
        previous_own: set[int] = set()
        for song in songs:
            entries = table.get(song.event_id, [])
            # One matrix row per song. A cell holds who is on that mic and starts with
            # ``CHANGE_MARK`` when the mic changes hands or is picked up before this song (the same
            # ``song_changes`` rule as the Changeovers table), so switches are visible in the grid.
            picked_up = {c["number"] for c in changes.get(song.event_id, [])}
            title = f"{song.title} ({song.cue})" if song.cue else song.title
            matrix_row: dict[str, Any] = {"song": f"{list_name}: {title}" if many else title}
            matrix_rows.append(matrix_row)
            for entry in entries:
                number = entry["channel_number"]
                used.add(number)
                matrix_row[f"m{number}"] = (
                    f"{CHANGE_MARK} {entry['name']}" if number in picked_up else entry["name"]
                )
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

        out["mic_matrix"].extend(matrix_rows)
        for number in sorted(used):
            matrix_columns.setdefault(number, label_of.get(number, f"Ch {number}"))

        # Who shares which mic, from the same need calculation as the tab's "N mics" card, so the
        # printed pool and the on-screen one agree. CPU-bound, hence off the event loop.
        need = await asyncio.to_thread(micplan_service.need_view, row, channels, config)
        for kind in need.get("types", []) if need.get("available") else []:
            for index, group in enumerate(kind["mics"], start=1):
                out["mic_pool"].append(
                    {
                        "list_name": list_name,
                        # Type and counts only on a type's first row; the renderer words them.
                        "mic_type": kind["type"] if index == 1 else "",
                        "people_count": kind["people"],
                        "mic_count": len(kind["mics"]),
                        "mic_no": index,
                        "people": ", ".join(group),
                    }
                )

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
    out["mic_matrix__columns"] = [
        {"key": f"m{number}", "label": label} for number, label in sorted(matrix_columns.items())
    ]
    return out


async def mic_plan_context(db: AsyncSession, context: JobOrVenue) -> dict:
    job = await load_subject(db, context)
    if not context.is_job:
        return {
            "job": job,
            "mic_songs": [],
            "mic_changes": [],
            "mic_patch": [],
            "mic_matrix": [],
            "mic_matrix__columns": [],
            "mic_pool": [],
        }
    return {"job": job, **await mic_plan_rows(db, context.id)}
