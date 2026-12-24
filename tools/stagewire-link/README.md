# Stagewire Link — local integration host

A small local program that connects **out** to Stagewire over WebSocket, receives the
channel list you push to it, and drives local integrations through plugins. The
bundled `mixing_station` plugin writes channel names/colours, DCA membership,
phantom power, input routing, bus/DCA/FX strips and send taps into Mixing Station
Desktop on the venue laptop. Nothing is written back to Stagewire.
Fader levels, mute states and EQ are never touched.

**No base scene file is involved.** Imported `.msz`/`.DAT` base scenes are only used
by the file export path in the web app. The utility talks to the running Mixing
Station app instead.

## Requirements

- Mixing Station **Desktop** on the same machine, connected to the console, with
  **Global Settings → API → HTTP REST** enabled (default port `8080`). Without a Pro
  licence the API stops after about 15 minutes.
- Network access from the laptop to your Stagewire instance (outbound WebSocket only;
  no inbound ports need opening at the venue).

## Plugins

Integrations live in `src/stagewire_link/plugins/` and implement the `UtilityPlugin`
contract (`key`, `label`, `apply`, `clear_stale`). The `mixing_station` plugin is
enabled by default; the `plugins` setting in Stagewire (or `PLUGINS` env var) is a
comma-separated list. The `ontime` plugin (enable the **Ontime** domain in the utility's
Stagewire settings and give it the Ontime URL, e.g. `http://127.0.0.1:4001`) reads the show
rundown for the **Mic plan** tab and writes one custom field back only after a plan is accepted in
Stagewire; see [`docs/ontime-mic-plan.md`](../../docs/ontime-mic-plan.md).

**Ontime version:** the plugin is verified against Ontime **4.16.0**. Ontime **4.7.0** does not
work: reading the rundown fails with `HTTP 404` on `/data/rundowns/...` (seen in practice; the
plugin uses the v4 rundown endpoints that 4.16 provides). Update Ontime on the Link computer to a
4.16 or newer release. Quick check on that machine:
`curl http://127.0.0.1:4001/data/rundowns` must return JSON listing the rundowns.

The `shure` plugin talks to Shure wireless receivers on their TCP port 2202 (see
[`docs/shure-integration.md`](../../docs/shure-integration.md)), and the `video` plugin pushes the job's
video snapshot (streaming destinations, source and MultiView labels) to hyperdeck-tools and reads
its telemetry back as proposals to approve in Stagewire. New integrations are added as new plugin
modules and enabled per utility without changing the WebSocket session engine, tray, or settings
UI.

## Lighting network check

Since protocol 34 Link can check the lighting network for the **Lights** tab: it sends one ArtPoll,
listens to Art-Net (UDP 6454) and sACN (UDP 5568) for a few seconds and reports the nodes and the DMX
it heard. The check never sends DMX. It needs no plugin or setting, only a network card on the lighting
network. Since protocol 35 it can also read the RDM fixtures on each universe (address, mode,
footprint) with RDM GET only. Since protocol 36 it can set ONE device's DMX start address, when an
editor picks the fixture and confirms in Stagewire, and reads it back. Since protocol 37 it can
identify a fixture: while an editor has Identify on, Link sends sACN at priority 200 on that
universe, repeating the console and flashing only the fixture's identify channel, until stopped. Since
protocol 38 the RDM read also asks for device and lamp hours, lamp state and status messages, where the
device lists them as supported, for the lamp check. Since protocol 39 it can show live DMX: while
someone has the view open in Stagewire, it listens to up to 4 universes and sends the levels as they
change (listen only). Since protocol 40 it keeps up to 16 universes at once, so the 3D view can
draw live light for a whole rig. See
[`docs/lighting-network-check.md`](../../docs/lighting-network-check.md).

## Install

Download the unsigned binary for your platform from the GitHub release:

| Platform | Asset |
|---|---|
| Windows x64 | `stagewire-link-windows-x64.exe` |
| macOS Intel | `stagewire-link-macos-x86_64.zip` (contains `stagewire-link.app`) |
| macOS Apple Silicon | `stagewire-link-macos-arm64.zip` (contains `stagewire-link.app`) |
| Linux x64 | `stagewire-link-linux-x64.tar.gz` |

The binaries are **unsigned** (no developer account), so the OS will warn on first run:

- **macOS:** unzip, drag `stagewire-link.app` to Applications, then right-click → Open (once).
  If macOS still refuses, run `xattr -dr com.apple.quarantine /Applications/stagewire-link.app`.
  Opening the app with no arguments starts Link if a token is saved, otherwise it opens the
  settings page. Settings are kept in `~/Library/Application Support/Stagewire Link`. For the
  command-line subcommands use `/Applications/stagewire-link.app/Contents/MacOS/stagewire-link settings`.
- **Windows:** *More info* → *Run anyway* in the SmartScreen dialog. Double-clicking the `.exe`
  behaves like the macOS app (runs if a token is saved, otherwise opens settings) and keeps
  settings in `%APPDATA%\Stagewire Link`, unless a `stagewire-sync-settings.json` already sits
  next to the `.exe` from an older release.
- **Linux:** `tar xzf stagewire-link-linux-x64.tar.gz` (the executable bit is preserved).

## Register the utility in Stagewire

1. In Stagewire, open **Sync utilities** from the navigation drawer.
2. Click **Register utility** and give it a name, e.g. `FOH laptop`. Click **Create**.
3. Stagewire shows a **token once** plus the exact **WebSocket URL** to use. Copy both
   immediately (the token is not shown again).
4. Put the token and URL into the utility's settings page (see below) and start it. The utility
   connects out to Stagewire's `/api/v1/ws/sync-utilities` socket using this token,
   sends a `sync.hello` with its name/platform/console, and appears as *Connected* in
   Stagewire. If the token is revoked or regenerated in the UI, the utility is
   disconnected and must be given the new token.

You can also push a channel list directly from a job's **console card → Sync** tab,
or from **Sync utilities** by choosing job → channel list → utility.

## Configure and run

The easiest way is the built-in settings page — no environment variables needed:

```sh
./stagewire-link settings
```

It opens `http://127.0.0.1:8787` in your browser with the Stagewire WebSocket URL, the
token from Step 3, the Mixing Station REST URL, and — if you set one — the API write
password and user. Saving writes `stagewire-sync-settings.json` next to where you run
the binary (permissions `0600`). Use `--no-browser` on a headless machine and open
the URL yourself.

Environment variables still work and override individual saved fields — useful for
scripted launches:

```sh
export STAGEWIRE_WS_URL="wss://your-stagewire-host/api/v1/ws/sync-utilities"
export STAGEWIRE_UTILITY_TOKEN="<the token from the UI>"
export MS_BASE_URL="http://127.0.0.1:8080"
# Only if you protected API writes in Mixing Station -> Global Settings -> Permissions:
export MS_API_PASSWORD="your-write-password"
export MS_API_USER="admin"        # the user passed to /auth/login
```

Then:

```sh
./stagewire-link check              # verify both connections
./stagewire-link --dry-run run      # show what would change, write nothing
./stagewire-link run                # connect and stay live
./stagewire-link --once run         # apply the first assignment then exit
./stagewire-link shortcut            # create a desktop launcher that runs `run`
```

The launcher is a Start Menu shortcut on Windows, a `.command` file on the macOS
Desktop, and a `.desktop` entry in the Linux applications menu. On macOS the first
launch may still need Right-click → Open because the binary is unsigned.

`run` also installs a **system-tray icon** (green check). Its menu has *Open settings*
(opens the local browser page) and *Quit*. If the desktop has no tray support — for
example a headless Linux server — the utility logs a warning and keeps running without
one. Use `--no-tray` to force headless mode. The tray icon is the Stagewire favicon. If port 8787 is
already taken (e.g. by an older utility process), set `STAGEWIRE_SETTINGS_PORT` to another port.

## Settings from Stagewire

You can also configure a registered utility from **Sync utilities → Settings** in
Stagewire: Mixing Station REST URL, console model, API write credentials and an optional JSON bag of extra
settings. Stagewire stores a revision, sends `sync.settings` over the same WebSocket,
and the utility saves it locally, applies it, and replies with `sync.settings.ack`.
The UI shows *Settings pending* until that acknowledgement arrives. On reconnect the
utility is sent the stored settings again, so a restarted client never keeps stale
configuration. Local-only secrets (WebSocket URL, utility token, API password) are
Stagewire connection URL/token stay local; the Mixing Station password is encrypted at rest in Stagewire.

## The utility name

There is no name setting in the utility: the name shown in Stagewire is the one you
entered when you registered the utility in **Sync utilities**. That name is the
identity Stagewire uses for the connection, assignments and status. The utility
reports platform, version and the console model it reads from Mixing Station's
`/app/mixers/current` endpoint on connect — no manual model setting is needed.

On each assignment the utility reads the current names/colours from Mixing Station,
saves a local `stagewire-sync-snapshot.json` before the first write, POSTs only the
differences, and reports the applied revision back to Stagewire. Live channel edits
arrive as regular job events on the same socket and are applied the same way.

## Troubleshooting

- **"An unhandled error occurred" in Mixing Station / HTTP 500 in the utility log** —
  an old build sent a bare JSON value. Rebuild with the current `build.py`; writes now
  send `{"format":"string","value":"..."}` as Mixing Station expects.
- **"Access Denied" / HTTP 400** — API write access is off. In Mixing Station open
  Global Settings (gear icon) → **Permissions** and enable API write access. If a
  password is set there, put it in the utility's settings. The utility calls
  `POST /auth/login` and sends the returned token verbatim in the `Authorization`
  header (as declared in Mixing Station's OpenAPI spec). It stops retrying until
  restarted.

## Additional console data

Stagewire's settings page has three toggles:

- **Sync DCA assignments** (off by default) writes `ch.N.grp.dca.<i>` from the list's DCA membership.
- **Sync soft patch / routing** (off by default) maps the first Stagewire patch connector to a
  Mixing Station input source. The enum labels are read from the console at runtime, so labels
  such as "dSnake 3" resolve to the correct numeric id on that console.
- **Sync bus / DCA / FX names and colours** (on by default) writes bus names/colours, DCA names/colours and FX return names. Console strip types, offsets, counts and mono/stereo flags are read from Mixing Station's `/console/information`, so they follow the connected desk. Outputs are allocated inside their own console type: if Stagewire has 20 mono mixes but the desk has four, the extras are skipped instead of overwriting FX sends or Main.
- **Sync 48V phantom power** is **off by default**. Enable it only when you are certain the
  connected microphones can take phantom power; Stagewire's `phantom_power` flag is then written to
  `ch.N.headamp.+48v`.

Each parameter is read first and only changed values are written.

## Send tap points

**Sync send tap points (pre/post fader)** is a separate opt-in toggle, off by default, because
send levels and destinations are usually easier to set on the console. When enabled, Stagewire's
channel `tap_point` is written to `ch.N.mix.sends.<i>.tap` on the sends that exist on that strip:
`post_fade` → Post Fader, `pre_eq` / `post_eq` → Pre Fader. Send levels and send routing destinations
are not synced.

## Stereo linking

**Link and unlink stereo pairs to match Stagewire** (`sync_stereo`, off by default, separate from
soft patch / routing) sets the console's `ch.N.link.linked` from the pairs in Stagewire's channel
list, and unlinks a pair Stagewire no longer has. It only touches channels that are in the list.
It needs a console with link switches (CQ, Qu; the GLD has none, its inputs are all mono), which Link
reads from Mixing Station and shows as a "Stereo linking" chip on the utilities page.

These consoles pair fixed neighbours (1+2, 3+4, ...): writing either strip flips both, so a
Stagewire pair such as 2+3 cannot exist there. Link reports it and leaves the strips alone instead
of linking 1+2, and it reads both strips back after each write and undoes a link the console did not
make as expected. Linking itself only sets the flag: it does not copy, reset or overwrite any
setting on either strip (measured on an offline Qu16), and afterwards editing one leg does not
move the other in Mixing Station.

**Keep the sound when unlinking** (`sync_stereo_copy`, also off by default, needs `sync_stereo`)
stops the secondary from jumping when a pair is unlinked. While a pair is linked the secondary
follows its primary, so removing the link would drop it back to its own, older settings. With this
on, Link first copies the lower channel's (Stagewire's primary's) EQ, dynamics, gate and delay onto
the higher one, through Mixing Station's channel presets, and only then removes the link. If the
copy cannot be made the pair is left linked and the problem is reported, because unlinking anyway
would change the sound. Linking itself never copies.

Only those four sections are copied: not the preamp gain or 48V (those belong to each leg's own
socket), not routing, the input source, name, sends or the fader / pan / mute. Only the secondary
strip is written: on an offline Qu16 the copy changed 0 of 3229 parameters anywhere else on the
mixer, so no other channel is affected. Recall is asynchronous and the console clamps out-of-range
values. Mixing Station offline cannot show what a real console's hardware does with a linked
secondary, so this rests on the assumption that a linked secondary follows its primary; check it
on a real console before relying on it.

## Clearing stale labels

**Sync utilities → Settings → Clear stale labels** (also available per utility in a channel
list's Sync tab) sends a one-shot `sync.clear_stale` command. It clears channel **names** on every
console strip the current Stagewire plan does not own (inputs, allocated buses, DCA and FX strips
are kept). It asks for confirmation first and cannot be undone — Mixing Station has no undo for
labels.

**Offline mode:** Mixing Station accepts REST writes while running offline, so this works there
too. However, offline changes only live in the app's simulated console state; when you connect to
the real desk, it reads the desk's own data and those changes are lost. To persist labels to
hardware, run the utility while Mixing Station is connected to the GLD.

## GLD bus layout

Allocation reads strip types, offsets, counts and mono/stereo flags from
`/console/information`. A GLD80 configured with 20 mixes exposes those as Mix strips, so they are
used automatically; a console with only four mono Mix strips can only receive four. Outputs that
don't fit are skipped with a single summary warning — never spilled into FX sends or Main.

## Colours

Stagewire patch connectors such as `xlr3` are resolved through the patch label (`In 1`) against the console's routing enums. The socket family comes from Stagewire's dSnake cabling: a stagebox on the console's first dSnake port uses `dSnake`, a box on the second port or chained off another stagebox uses `dSnakeExp` (expansion). This covers an AR84 on the AR2412's expansion port even though the connector still shows `xlr3`. Each stagebox also gets a channel base from its position in the dSnake chain: the main AR2412 uses 1–24, the first expansion box 25–32, the second 33–40, so two AR84s never both write to `dSnakeExp 01`. Draw the dSnake cables in Stagewire for this to apply. Without a drawn cable the device name is the fallback (AR2412 → dSnake, AR84 → dSnakeExp), then the configured family (`dSnake` by default). Link reads the console's own socket labels, so the family spelling and the local-socket offset (GLD's `Lcl 41…` is offset 40) are detected; the configured family and offset are only a fallback when the labels cannot be read. A console with no patch matrix has a per-channel source switch instead (Qu: Local / dSnake / USB; CQ: Analog / SD-USB). There Link picks the source from the same cabling: a dSnake connector selects `dSnake`, a Local connector selects `Local` (CQ: `Analog`). USB and SD playback are never chosen from a patch, and a patch whose origin is unknown (no cable drawn, no recognisable device) leaves the input alone. Which dSnake channel a Qu input listens to cannot be set through Mixing Station, so only the source is switched. Unmatched sockets are skipped with one concise warning.

Stagewire colours are hex; Mixing Station uses console-specific numeric IDs. Link reads the
connected console's own palette (the `cfg.color` definition) and picks the nearest colour by name,
so a CQ gets White 0, Red 1, Orange 2, Yellow 3, Green 4, Blue 5, Purple 6. 48V, the DCA and send
counts and the patch matrix are read the same way (`capabilities.console` in `sync.hello`, shown on
the Link utilities page). Only when the palette has no recognisable names (the GLD's) does Link
fall back to the fixed table. For GLD the confirmed IDs are `1` red, `3` yellow, `4` blue and `7` white. Colours that are
not close to one of those are skipped, so the desk keeps its existing colour rather
than getting a wrong one.

## Development

```sh
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
./.venv/bin/python -m pytest -q

# Build the unsigned one-file binary for your current platform:
./.venv/bin/python build.py --clean
# → dist/stagewire-link (stagewire-link.exe on Windows, stagewire-link.app on macOS)
```

You can run the resulting binary directly, e.g.
`./dist/stagewire-link settings` or `./dist/stagewire-link check`.

CI runs the tests, and a release uses this same `build.py` on its Windows/macOS
(x64 + arm64)/Linux matrix and uploads the unsigned binaries to the GitHub release.
