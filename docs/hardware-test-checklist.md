# Hardware test checklist: live names and person presets

Everything so far was run against **Mixing Station Desktop in offline mode with a GLD model** and
against fakes (see [person-presets.md](person-presets.md), "Not yet verified on hardware"). This is the
plan for the first runs on real consoles: a **CQ-18T first**, then the **GLD** while it is being set
up if there is time, then the **rehearsals**.

How to read it: do the steps in order, stop at the first thing that surprises you, and write down what
you saw (the "Note" lines). A surprise is useful information, not a failure of the test. Steps are
ordered from harmless (read-only) to the ones that write to the console.

## Before any console

- [ ] Stack and Link are the **current build**: rebuild the stack, then in `tools/stagewire-link/` run
      `./.venv/bin/python build.py` and start `dist/stagewire-link`. The Link utilities page must show
      it **without** the "Update available" badge (protocol 5).
- [ ] Mixing Station Desktop is running, connected to the console, with the **REST API on** and, if you
      use one, the API password set in Link's settings. Writes need write access (Mixing Station:
      Global Settings -> Permissions). Without it Link logs "access denied" and stops writing.
- [ ] `dist/stagewire-link check` prints `Mixing Station REST: ... (connected)`.
- [ ] Keep the Link terminal visible: it logs every write (`wrote /console/data/set/...`), every
      preset action (`presets: ...`) and every refusal.
- [ ] **Dry run first** if you want to see what Link would do before it does it:
      `dist/stagewire-link run --dry-run` logs the changes and writes nothing (names and presets).

## Part A: any console (the CQ-18T first)

### A1. Read-only: what does this console look like to Stagewire? (no writes)

- [ ] Open the Mic plan tab with the Link utility selected. In **Person presets -> What a preset may
      change** the checkboxes are the console's own scopes.
  - Note: which scopes are listed? Does `EQ` and `Dyn` (or the console's equivalents) appear? If the
    list is empty, the console did not answer `/app/presets/scopes` (a model difference, not a fault).
- [ ] Capture a **baseline** from a spare/unused channel (the mic tile's microphone button). This only
      *reads* the channel. The card should say "Captured from ...".
- [ ] Open its editor (pencil). Within a few seconds the "Reading the console's ranges..." banner should
      go away.
  - Note: **which tabs appear** (EQ / Compressor / Gate / Preamp / Main / Sends / Delay / Config)? A tab
    only appears if the console's blob contains that section.
  - Note: do the knobs have sensible ranges, or is the "ranges could not be read" banner shown? Missing
    ranges mean the console names its parameters differently from the GLD (the code asks `peq`, `dyn`,
    `gate`, `headamp`, `mix`, `delay`, `grp`).
  - Note: the EQ graph: how many bands does the console have, are they all shown?

### A2. Live names (names only, the part to trust first)

- [ ] Make a mic plan in the usual way (read the rundown, tick mics, accept). With **"Show who is on each
      mic live"** on, run a song in Ontime.
  - Expect: the strip of the singer's mic shows their name when the song starts, and the channel-list
    name again when it ends or the mic is idle.
  - Note: name limits. Names are fitted to the console's own rule (length, characters); look in the
    Link log for `rejected the value` lines and check that long or Swedish names still look right.
  - Note: how long between pressing play in Ontime and the name changing on the desk?
- [ ] Stop Ontime mid-song, restart Link, unplug the internet: names should keep following the show
      (Link caches the plan and follows Ontime itself).

### A3. Presets on a spare channel (the first writes)

Use a channel nobody needs. Presets are **off by default**; this step switches them on for one test.

- [ ] Pick the scope: **EQ + Dyn only**, never Main (faders). Save the scope.
- [ ] Capture a **common baseline** from the spare channel, and a **person preset** for one person from
      another spare channel you have set up differently (change an EQ band and the compressor
      threshold on it by hand first).
- [ ] Switch **Apply person presets during the show** on, with a plan where that person sings, and
      start their song.
  - Expect: their EQ/compressor settings appear on their mic when the song starts, and the mic goes
    back to the baseline when the song ends.
  - Note: time from song start to the settings appearing. Check the Link log for
    `presets:` lines and the Mic plan tab's "Last cue" report (`ok` / `adjusted` / `failed`).
  - Note: **`adjusted`** means the console rounded a value; **`failed`** means it ignored the recall.
    A `failed` is worth a screenshot of the Link log.
- [ ] Confirm that **faders and names were not touched** by a preset (look at the channel before/after).
- [ ] Switch presets **off** during a song: the mic should return to its baseline.

### A4. The editor against this console

- [ ] Edit a preset: drag an EQ band, turn a compressor knob, save. Play the song again.
  - Expect: the change is on the console. A value like attack/release/frequency/Q may read back slightly
    different (the console snaps to its own steps).
- [ ] If the console offers **Preamp / Main / Sends / Delay / Config** tabs: read the warnings, and do
      **not** change +48V or a fader on a live channel.

### A5. Learn from the show (optional, only after A3 works)

- [ ] Switch **Learn from changes made during the show** on. During a song, tweak the EQ of the singer's
      mic on the desk and leave it for a few seconds.
  - Expect: after about 3 s the person's card says "Learned in the show"; the next song uses it.
  - **Undo** on the card puts back what was captured before.
  - Note: do console scene recalls or other apps changing the mic get "learned"? (They would; that is
    why this is off by default.)

## Part B: the GLD (when it is being set up)

Repeat Part A. Then, because this is the console the offline model imitated, compare:

- [ ] Do the same scopes and tabs appear as in the offline model (Headamp, Config, Gate, Dyn, EQ, Sends,
      Routing, Delay, Main, Name, Insert Routing, Insert (FX))? Routing and the name are never editable;
      the inserts returned nothing in the offline model.
- [ ] **Timing**: how long does a recall take on the real console over the network? (Offline it was a few
      milliseconds.) If a cue with several mics feels slow, note how many mics changed at once.
- [ ] **Clamping**: do capture -> apply -> capture on a spare channel and compare. The offline model
      clamped never-initialised values (attack 0.001, gain -90); a real channel probably does not.
- [ ] Per-mic baseline vs common baseline: capture a common baseline, give one mic its own, and run a
      song that uses both.
- [ ] The wider sections (Preamp gain/pad, Delay, Main, Sends, Config) on a **spare channel only**.

## Part C: the rehearsals

Minimum: **live names**. If there is time and the earlier parts went well: presets for the EQ and
compressor on a few mics. Always:

- [ ] Have the **plan accepted** and a **baseline** for every mic that will get a preset. A mic without a
      baseline is never touched.
- [ ] Keep presets and learning **off** until the names run correctly.
- [ ] Know the quick ways back: switch **Apply person presets** off in the Mic plan tab (mics return to
      their baselines), stop Link (nothing more is written), or re-capture a baseline.
- [ ] Afterwards: copy the Link log and `stagewire-link-state.json` (it holds Link's cached tables and
      which mic carries whose preset) if something looked wrong.

## What to send back

For each part: which console, which steps passed, anything in the Notes above, and the relevant lines
from the Link log. The most useful single thing is the **list of scopes and tabs a console shows**,
because that tells us how much of the GLD-shaped code carries over.
