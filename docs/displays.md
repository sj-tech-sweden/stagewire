# Showday display screens (issue #199)

A display screen is any browser on a stage monitor, FOH tablet or green-room TV. It shows what an
operator assigns it, and it needs no login on the screen itself.

## Pairing

1. The screen opens `/display`. It generates a random device token, keeps it in `localStorage`
   (`sw_display_token`), and registers it with `POST /api/v1/display/pairing`. The server stores only
   a SHA-256 hash of the token, and answers with a 6-character code (no `0 O 1 I L`) valid for
   15 minutes. Re-registering the same token returns the same code while it is still valid, so a
   reload does not change the code.
2. The screen shows the code and a QR of it, and connects to `/ws/display/pending?token=…`. It waits
   for `display.claimed`.
3. An operator with a manager or admin role claims the code on the job's **Displays** page
   (`/jobs/{id}/displays`) with `POST /api/v1/display/claim`, which sets the name, the job and the
   first view. The code is spent on claim. An expired code gets `410`.
4. The pending socket receives `display.claimed`, and the screen opens `/ws/display?token=…`.

A paired screen reconnects with the same token after a reboot or reload, with no operator action.
It shows its last cached view (`sw_display_snapshot`) at once and resyncs when the socket is back.
Removing a screen sends `display.unpaired`, revokes the token, and reloads the screen into pairing.

## Messages

Server to screen (`/ws/display`):

- `display.config`: `{screen, preset, grid, planning}`. The whole view, sent on connect and after
  every change. `grid.widgets[]` carries `{type, span, source}`. `source` is `planning` (stagewire's
  own plan) or `link` (live telemetry, phase 2).
- `display.banner`: `{id, text, tone: info|warn|alert, seconds|null}`. Not stored, pushed once.
- `display.unpaired`.

Screen to server:

- `display.hello`: `{viewport: {width, height}}` on open and on resize.
- `display.heartbeat`: every 15 s. Keeps the screen `online`; 45 s without one reads `offline`.

Operator tabs follow the job room: `display.upsert` (a full screen read, including `status`) and
`display.removed`.

## REST

| Method | Path | Who |
| --- | --- | --- |
| POST | `/display/pairing` | anyone (the display) |
| GET | `/display/screens?job_id=` | signed in |
| POST | `/display/claim` | manager, admin |
| PATCH | `/display/screens/{id}?job_id=` | manager, admin (name, preset, custom grid) |
| DELETE | `/display/screens/{id}?job_id=` | manager, admin (remove) |
| POST | `/display/screens/preset` | manager, admin (bulk switch) |
| POST | `/display/screens/banner` | manager, admin (bulk; `screen_ids: null` means all) |
| GET | `/display/presets?job_id=` | signed in |
| POST / DELETE | `/display/presets[/{id}]` | manager, admin (custom views for one job) |

## Presets

Built-in views ship in `api/app/domains/display/presets.py`, shared by every job:
`stage_tech`, `foh_overview`, `green_room`, `line_check`. Operators add custom views per job, built
from the same widget types. A widget renders its planning data when it has any, and otherwise says
it is waiting for Link.

## Phase 1 and what follows

Phase 1 (this change): pairing, claim, the screen manager, live preset and banner control, offline
caching, and the mic and performer board from the channel lists.

Phase 2 adds live telemetry from Link: Ontime clock and rundown, Shure wireless health, Mixing
Station channel state, and FreeShow context. That requires a Link protocol bump (AGENTS.md section 12).
Phase 2 also adds the changeover diff card and the line-check matrix, which need block data.
