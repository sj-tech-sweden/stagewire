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

## Live sections (phase 2)

Link reports live state for a job, and the server keeps the latest value of each section in the
realtime cache (Valkey when on, in-process otherwise). Each change goes to the job's screens as
`display.live` `{section, data}`, and a new screen gets every section in its `display.config`.
Values are cached for 60 s, never written to the database.

| Section | Source | Link message | Protocol |
| --- | --- | --- | --- |
| `ontime` | Ontime `/api/poll`: `timer.playback`, `timer.current`, `timer.duration`, `eventNow` | `ontime.playback` | 14 |
| `rundown` | Ontime's running order, sent with each timer message (`schedule`); falls back to the mic plan's rundown for older Links | `ontime.playback` | 18 |
| `custom` | Custom fields of the running event, the field keys the show uses and their labels (`custom_labels`) | `ontime.playback` | 18 |
| `shure` | Shure receivers: levels, frequency, reachable, battery bars | `shure.status` | 13 (battery 15) |
| `mixer` | Mixing Station: mute (`ch.N-1.mix.on`) and signal (metering subscription) | `mixer.status` | 16 |
| `freeshow` | FreeShow output: cleared, slide text, group, show name, slide index | `freeshow.live` | 17 |
| `changeover` | Derived from the mic plan's written blocks, against the running event | none (uses `ontime.playback`) | - |
| `link` | Utility presence: connected, out of date, version | none (refreshed on connect, hello, disconnect) | - |

### Signal, and why it holds

A channel lights above -50 dB and stays lit until it has been below -60 dB for 1.5 s. Without the
hold, sources that come and go flicker between phrases. A reading older than 2 s is unknown, never
silence. Mixing Station's silence floor differs between desks (about -90 dB on one, -100 to -110 dB
on the CQ-18), which both sit far below the on threshold.

### Verified and not verified

Verified on the running services on this machine:

- Ontime: a test event started and stopped. `timer.current` counts down in ms, `playback` is `play`
  while running, `eventNow` carries the id and title.
- FreeShow: the output was started and cleared. `get_output_slide_text`, `get_output_group_name`,
  `get_cleared` and `get_output` (no id, giving the slide and show) return the values the parser
  reads.
- Mixing Station (Allen & Heath CQ-18, 192.168.8.208): mute reads are booleans, the metering
  subscription returns levels for all 32 strips, and the fed strips light (3 Spotify, 10, 25
  Teams bus). Strip = channel number - 1.

Not verified (needs hardware):

- Shure: the battery bar read (`BATT_BARS`) comes from Shure's command reference and has not been
  checked on a receiver. The audio-level scale and the audio threshold used by the line-check
  widget (above zero) are placeholders. RF diversity and transmitter mute are not read at all.
- The hysteresis under intermittent sources on the CQ-18 (the sample so far had steady sources).

## Custom views

A custom view is a list of widgets, each with a width (1-4 of the grid) and, for the custom fields
widget, the field names to show in order. The editor (on the Displays page) draws the view with the
same components a screen uses, using the job's current planning and live data, so the preview is
what the screens show. Built-in views are fixed in code: edit one by copying it first.

## Pairing and control security

The pairing endpoint is public, so it prunes expired unclaimed screens on each request. It has no
rate limit yet. The device token is the screen's only credential, and only its SHA-256 hash is
stored. Claiming needs a manager or admin. Screens only ever receive their own job's sections.

## What remains

- Shure hardware checks (above).
- Rate limiting on the public pairing endpoint.
- Live Link plugin status on the link section (Link does not report per-plugin status yet).
