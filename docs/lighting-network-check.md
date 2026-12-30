# Lighting network check (Link protocol 34)

A read-only check on the **Lights** tab: Stagewire Link listens to the venue's lighting network for a
few seconds and Stagewire compares what it heard with the job's universes and fixture patch. Link
never sends DMX for this, so running the check cannot change what any fixture does.

## Linking a job's lighting to a Link

Like a sound list (one list per Link, #375), a Link serves the lighting of **one job at a time**. On
the Lights tab you pick the Link (connected first, with its status and the job it is already on) and
press **Link lighting**. Linking moves the Link off any other job (`lighting_sync_assignments`, unique
per Link). The check only runs through a Link linked to the job.

- `GET /api/v1/lighting/links?job_id=&utility_id=`, `POST /api/v1/lighting/links` `{utility_id, job_id}`,
  `DELETE /api/v1/lighting/links/{id}`. Changes are published as `lighting.link.upsert` /
  `lighting.link.delete` to every job room they touch.

## What Link does

`tools/stagewire-link/src/stagewire_link/lighting_net.py`, on a `lighting.scan` request:

- sends **one ArtPoll** (UDP 6454, broadcast on each of the laptop's /24s and 255.255.255.255) and
  collects the ArtPollReplies: node IP, names, and the port-address each output port is set to;
- listens to **Art-Net DMX** (UDP 6454) and **sACN / E1.31** (UDP 5568, joining the multicast groups of
  the job's universes and the E1.31 universe-discovery group);
- after `seconds` (1-10, default 3) sends one `lighting.scan.result` with, per universe heard: the
  senders (IP, sACN source name and priority, packets per second, preview flag), the slot count, and
  the slot runs that carried a level above zero.

Both UDP ports are opened shared (`SO_REUSEADDR`/`SO_REUSEPORT`), so console software on the same laptop
keeps working. If a port cannot be opened the result says so in `warnings`.

## What Stagewire reports

`api/app/domains/lighting/network.py` (`compare`). Per planned universe (universe nodes plus every
universe a fixture is patched in):

| Status | Meaning |
| --- | --- |
| `ok` (Receiving) | Heard. |
| `short` (Too few slots) | Heard, but the sender sends fewer slots than the last patched fixture needs. The fixtures past the end are listed. |
| `conflict` (Two sources) | Two Art-Net senders, two live sACN senders tied at the top priority, or both Art-Net and sACN. |
| `not_heard` (Not heard here) | Nothing heard **from this laptop**. Art-Net that a console unicasts to its nodes never reaches the laptop, so this is shown grey, as a hint, never as a fault. |

It also lists the node ports that output each universe, the fixtures that showed no level while Link
listened (they may just be dark), universes heard that are not in the patch, and every Art-Net node.

**Art-Net numbering.** Link reports raw port-addresses. The operator picks the mapping: "Art-Net
0:0:0 is Universe 1" (grandMA3 and most consoles, the default) or "Art-Net 0:0:1 is Universe 1". sACN
universes map one to one.

## Messages

- `POST /api/v1/jobs/{job_id}/lighting/network-check` `{utility_id, seconds, artnet_base}` (editors).
  404 for an unknown Link, 409 when it is not linked to the job, offline, or older than protocol 34.
- Server to Link: `lighting.scan` `{request_id, job_id, universes, seconds, context}`. `context` is
  signed (HMAC with the server's JWT secret over request, job, Link and numbering) and Link echoes it,
  so any API worker can trust the job id in the reply without shared state, and a Link can only report
  into a job it was asked about.
- Link to server: `lighting.scan.result`. Server to the job room: `lighting.network.result` (realtime
  only; nothing is stored, the check is simply run again).

# RDM patch check (Link protocol 35)

**Read RDM** on the linked Link (Lights tab) asks the Art-Net nodes which RDM fixtures are on each of
the job's universes and reads how each one is set. The read is read-only: it sends RDM GET requests
and nothing else. Changing an address is a separate, confirmed step for one device (see "Setting one
device's address" below).

## What Link does

`tools/stagewire-link/src/stagewire_link/lighting_rdm.py`, on a `lighting.rdm` request with the
universes' Art-Net port-addresses:

1. one **ArtTodRequest** (broadcast) for those port-addresses; each node answers with **ArtTodData**,
   the RDM UIDs on that port from the discovery it runs itself (Link never flushes a node's table);
2. for every UID, RDM GETs inside **ArtRdm**, sent to the node that reported it: `DEVICE_INFO` (start
   address, footprint, personality), `MANUFACTURER_LABEL`, `DEVICE_MODEL_DESCRIPTION`, `DEVICE_LABEL`
   and `DMX_PERSONALITY_DESCRIPTION`. One request at a time per node port (an RDM line is half
   duplex), ports in parallel, 1 s per answer, at most 512 devices and 90 s;
3. `lighting.rdm.progress` (`read`/`total`, throttled) while it reads, then one `lighting.rdm.result`.

Link's controller UID uses the E1.20 prototyping manufacturer range (0x7FF0) with a random device id.

## What Stagewire reports

`network.compare_rdm`: a device is tied to a fixture **only** when it starts at the fixture's exact
universe and address. Nothing is guessed.

| Fixture | Meaning |
| --- | --- |
| RDM match | A device starts at its address with the same footprint. |
| Other mode | A device starts there with another footprint (its current personality is shown). |
| Two devices | Two devices start at that address. |
| No RDM answer | No RDM device starts there (grey: many fixtures have no RDM or have it off). |

Devices that are not cleanly matched are listed under the universe: **Not in patch** (starts where no
fixture starts), **Same address**, **Overlaps** (its channels run into another fixture), **Did not
answer**. A universe with no node port answering says so.

`POST /api/v1/jobs/{job_id}/lighting/rdm-check` `{utility_id, artnet_base}` (editors, the same
linking/connected rules as the network check; 409 for a Link older than 35). Events in the job room:
`lighting.rdm.progress`, `lighting.rdm.result` (realtime only).

## Setting one device's address (Link protocol 36)

A device listed as **Not in patch** or **Same address** has a **Set address** button (editors only).
The dialog asks which fixture the device is. It only offers fixtures on the same universe that no RDM
device answers for yet ("No RDM answer"), and preselects one only when it is the only choice. It warns
when the device's current mode uses another footprint than the patch, and when the new range would
run into another RDM device. The confirm names the device (UID, model, label), where it is now and
where it goes. Only the start address is changed, never the mode, and never more than one device.

The new address is always the fixture's own patch address: the request names the device and the
fixture, and the API reads the address from the patch. It refuses a fixture on another universe.

Link (`lighting_rdm.set_address`):

1. sends a fresh ArtTodRequest for that port-address and uses the node that lists the device now. It
   refuses if no node lists it, or if two nodes do;
2. reads `DEVICE_INFO` (the address before), sends one `SET DMX_START_ADDRESS`, waits (ACK_TIMER's
   time, at most 5 s) and reads `DEVICE_INFO` again;
3. reports `ok` only when the read-back address is the one asked for. A NACK is reported with its
   reason (for example "write protected"). So is a device that ACKs but keeps another address.

Link runs one change at a time and refuses one while an RDM read is running.

- `POST /api/v1/jobs/{job_id}/lighting/rdm-set` `{utility_id, uid, port_address, fixture_id,
  artnet_base}` (editors; 409 for a Link older than 36, 422 for a fixture without a patch address or
  on another universe).
- Server to Link: `lighting.rdm.set` `{request_id, job_id, uid, port_address, address, context}`.
  The context signs the job, Link, device, port-address, address and fixture, so a reply can't be
  replayed for another fixture or address.
- Link to server: `lighting.rdm.set.result` `{uid, ok, previous, address, footprint, node_ip, error}`.
- Job room: `lighting.rdm.set.pending` when the change is sent and `lighting.rdm.set.result`
  (`ok`, `previous`, `read_back`, `error`, plus the signed fixture and address), so everyone on
  the job sees the change. Read RDM again afterwards to see the device on its fixture.

# Identify a fixture (Link protocol 37)

With **Identify** switched on (Lights tab, editors only), every fixture row gets a flash button.
Tapping it makes the Link linked to the job's lighting flash that fixture. A new tap moves identify
to the next fixture, and **Stop** or switching Identify off ends it. Identify also ends by itself
after the chosen time (2-30 minutes, default 10), and when Link loses its connection to Stagewire.
While it runs, everyone on the job sees a banner: what is flashing, through which Link, who started
it, until when, with **Stop**.

## Which channels

Stagewire knows no channel layouts, so identify drives only the channels an editor set for the
fixture's **mode** (`identify_channels` on the mode: up to 8 channels within the mode, each with a
level). The first time a fixture of a mode is identified, the Lights tab asks for them and saves
them on the mode. **Channels** on the banner changes them later.

Usually that is the dimmer, and on a fixture that mixes its colour also red, green and blue (or
white). An RGB fixture whose colour sits at 0 shows nothing when only the dimmer is raised. The
channels all flash together. A mode without channels is refused rather than guessed. Every other
channel is left to the console.

## What Link sends

`tools/stagewire-link/src/stagewire_link/lighting_identify.py`:

- sACN (E1.31) on the fixture's universe at **priority 200**, about 25 frames a second, out of every
  network interface. Receivers that follow E1.31 take the highest-priority source for the whole
  universe, so Link repeats the console's frame for that universe (heard over sACN, or Art-Net on
  the matching port-address) and only changes the identify channels. They flash between the level
  and 0, half a second each.
- When it stops, three "stream terminated" packets, so receivers go back to the console at once.
- Link's own packets are never repeated (they are told apart by Link's CID).

Limits, shown on the banner:

- **Art-Net from the console.** Art-Net has no priority, so whether a node follows Link's sACN
  depends on its merge settings.
- **No console heard.** If no console is heard on the universe, the rest of it is dark while
  identify runs.

## Messages

- `POST /api/v1/jobs/{job_id}/lighting/identify` `{utility_id, fixture_id, minutes, artnet_base}`.
  Editors only. 409 for a Link that is not linked, offline, or older than 37. 422 when the fixture
  has no patch address, no mode, or its mode has no identify channel.
- `POST /api/v1/jobs/{job_id}/lighting/identify/stop` `{utility_id}` (editors).
- `GET /api/v1/jobs/{job_id}/lighting/identify` gives the last status (`{"active": false}` when
  none). It is cached in Valkey until the run's end time, so a page opened later sees it.
- Server to Link: `lighting.identify` `{action: start|stop, request_id, job_id, universe, address,
  artnet_port_address, levels, minutes, context}`. The context signs the job, Link, fixture, label
  and who started it.
- Link to server: `lighting.identify.status` `{active, universe, address, until, mirrored, error,
  ended}`. Server to the job room: `lighting.identify.status`.


# Lamp check (#398)

A walk-through checklist on the Lights tab ("Lamp check", job only). It works without Link.

- Each patched fixture is marked **OK** or **Faulty**; a faulty one gets a note. A second tap on
  the mark that is already set takes the fixture back to unchecked. "Unchecked only" hides what is
  done; "Start over" clears the job's marks.
- Editors mark; everyone on the job sees the marks live (`lighting.check.upsert`,
  `lighting.check.delete`, `lighting.check.reset` in the job room). With identify on, each row has
  a flash button too.
- A faulty fixture can be sent to Stockwire as a **defect report** (`POST
  /api/v1/inventory/defect-reports` on the rental side, severity medium, the note plus the job and
  who reported it). Only a fixture linked to its Stockwire unit (its inspector's Stockwire asset)
  can be sent: a fault is never guessed onto a unit. It is sent once; the check keeps the report's
  id, and marking the fixture OK later does not close the report in Stockwire. The Stockwire API
  key needs the editor role there.

API: `GET/DELETE /jobs/{id}/lighting/checks`, `PUT/DELETE /jobs/{id}/lighting/checks/{fixture_id}`,
`POST /jobs/{id}/lighting/checks/{fixture_id}/stockwire`. Rows are keyed by fixture id and are not
copied with a job.

## Health over RDM (Link protocol 38)

The RDM check also reads each device's health, but only the PIDs the device lists in
SUPPORTED_PARAMETERS (so a device that ignores unknown PIDs costs no timeouts): DEVICE_HOURS,
LAMP_HOURS, LAMP_STRIKES, LAMP_STATE and STATUS_MESSAGES (advisory and worse; standard status ids
are named from E1.20, a maker's own ids through STATUS_ID_DESCRIPTION). Reading status messages
takes them off the device's queue, as any RDM controller does. The RDM report and the lamp check
rows show it; a warning or error is red. Most LED fixtures have no lamp, and many report no hours.
The RDM report is not stored, so the lamp check shows health after an RDM check in that session.

# Live DMX monitor (Link protocol 39, #399)

On the Lights tab, "Live DMX" (job only) shows up to 4 universes' 512 levels as the console sends
them, with each patched fixture's channels outlined and named, the sources heard (sACN name, IP and
priority; Art-Net sender IP), and a warning when sources fight (two sACN sources on the top
priority, two Art-Net senders, or sACN and Art-Net at once).

- An editor picks universes and presses Watch (`POST /jobs/{id}/lighting/monitor`); the view renews
  every 10 s and Link stops a universe 30 s after the last renewal (or at Stop,
  `.../monitor/stop`), so a closed tab never leaves Link listening. Link only listens.
- Link reports the source a node would most likely output: the highest-priority sACN source, else
  the latest Art-Net sender. It sends at most 10 updates a second per universe, only the changed
  channels, and the whole universe every 5 s and whenever the sources change.
- `lighting.monitor.frame` carries a context signed for the job and Link; the API drops a frame
  without a valid one and publishes the rest to the job room (not stored). Everyone on the job sees
  the view while someone watches.
- Art-Net numbering follows the job's last network check (Universe 1 = Art-Net 0:0:0 by default).
  Unicast Art-Net to a node's own IP can't be heard by the laptop: such a universe shows a hint.

# Live light in the 3D view (Link protocol 40)

The job's 3D view has a "Live light" toggle (job only, shown when the plot has patched fixtures).
With it on, the job's linked Link listens to every universe the drawn fixtures are patched on (the
live DMX monitor above, renewed every 10 s) and each fixture's beam follows what it hears: output,
colour, pan/tilt and zoom. It is a basic visualiser: a soft cone to the first surface the beam
meets, a spot where it lands and a glow at the lens. The 8 brightest fixtures also light the stage
and gear for real (three.js spot lights, shadows optional), lit fixtures without a Stockwire model are
drawn as par cans and moving heads, a Haze slider sets how much of the beams shows in the air, and
an editor can tap a lit fixture to aim it (yaw, pitch, roll, height) like a camera. Shutter, gobos
and colour wheels are not drawn.

- **Channel layout per fixture mode** (`FixtureMode.visual`): which channel is the dimmer (and its
  fine byte), red/green/blue/white/amber/lime/UV, cyan/magenta/yellow, pan/tilt (and fine), zoom;
  plus the beam angle (at zoom 0 and at full), and the pan/tilt travel. Set in the fixture library
  ("3D layout" on a mode) from a preset or by hand, or filled from the GDTF files in an MVR import
  (an import never replaces a layout an editor set). A fixture whose mode has no layout is drawn
  dark: Stagewire does not guess the dimmer channel.
- **Layouts Stagewire knows** (`api/app/domains/lighting/known_layouts.py`): when an editor turns on
  live light, a mode that never had a layout gets the one of the same maker, model and mode in your own
  fixtures or the QLC+ library. An uncertain match is left alone, and so is a layout an editor set or
  cleared. The status line names the fixtures that stay dark.
- **Aim**: a fixed fixture shines out of its front, so it is aimed with the plot's yaw and pitch. A
  moving head points away from its base at pan/tilt centre: down when it is 1 m or more above its
  floor, up when it stands lower; tilt tips it towards its front, pan turns that about the base.
- A load hung on a truss or point with a trim and no elevation of its own is drawn under the truss
  in the 3D view (view only, nothing saved).
- From protocol 40 Link keeps up to 16 universes at once (4 before); the API refuses more than the
  Link keeps. Universes past that are named in the view's status line.
- Watching needs an editor (as the monitor table does). A viewer sees the light while an editor has
  it running. The view stops renewing when closed and Link stops 30 s later.

### Straight from Stagewire Console

A connected Stagewire Console (the lighting console program,
`api/app/domains/lighting/live_console.py`) sends the 3D view its light itself: no Link, no Art-Net or
sACN between them, and it comes before a Link when both are there. The console signs in with a code
(`docs/architecture.md`, section 6) and opens the job's own socket as an editor.

- Console to server: `lighting.console.hello` `{name}` when it connects and every 10 s (it counts as
  gone after 25 s, or at once when its socket closes), and `lighting.console.frame`, one universe in
  the shape of Link's frame. Those reach the views as an ordinary `lighting.monitor.frame`.
- Server to console: `lighting.console.wanted` `{seconds}` while someone has live light on. The console
  sends every universe whole at once and stops when that time is up, so nothing is sent for nobody.
- Server to the job room: `lighting.console.status` `{online, name}`. `GET
  /api/v1/jobs/{id}/lighting/console` answers the same for a page that opens later.

### Fixture profiles from the QLC+ library, and simple looks

- **Fill from the QLC+ library.** Each fixture type in the fixture library has a search box that looks
  up the QLC+ fixture definitions bundled with the API (Apache-2.0, about 1,800 fixtures, see
  `api/app/domains/lighting/data/README.md`). Picking a fixture sets every mode's 3D layout: dimmer,
  colours, pan/tilt, zoom, the shutter's strobe ranges, colour and gobo wheel slots, pixel cells, the
  shape and the size. Modes the type lacks are added with the library's channel count; a type's own
  shorter mode keeps its count and drops what lies past it. Regenerate the data with
  `api/scripts/make_qlcplus_visuals.py` from a checkout of the QLC+ `resources/fixtures` folder.
- **What the 3D view draws from that.** A strobe flashes at its rate, a closed shutter is dark, a colour
  wheel tints the beam, a gobo shows as a pattern in the spot and as rays in haze (a pattern per slot
  number: the real gobo picture is not drawn), a pixel bar shows a beam per cell, and a moving head's
  yoke and head turn with pan and tilt.
- **Simple looks** ("Looks" in the 3D view). A colour, level, effect (steady, rainbow, chase, sweep),
  strobe, and for moving heads a position and gobo, per kind of fixture. Nothing is sent to the rig and
  no Link is needed; every patched fixture is drawn. Looks are saved on the job (table
  `lighting_looks`, `lighting.look.upsert` / `.delete`), so the crew sees them; editors save and delete,
  and a copied job takes them with its lights. Looks a browser kept before are moved over once by an
  editor. White can be picked at a colour temperature (2700 to 6500 K). Closing the panel keeps the
  look on (to see it with the whole width); "Lights off" in the status line ends it. While the rig is lit
  the drop lines and front arrows that help place gear are hidden.
- No open library of fixture 3D models was found. GDTF Share has models, but its terms forbid
  redistribution, so it could only ever be an import with each organisation's own login.

### GDTF Share with the organisation's own login, and aiming by a tap

- **GDTF Share** (Settings > GDTF Share). An admin enters the organisation's own GDTF Share login
  (the password is stored encrypted and never sent back). The fixture library then offers "Fill modes
  and 3D layouts from GDTF Share" per type: the API signs in, lists GDTF Share's fixtures (cached two
  hours, their recommended refresh), and on a pick downloads that revision, reads its modes, shutter,
  wheels and pixel cells, and keeps only those; the .gdtf file is not stored. Each hit is labelled
  Manufacturer or User, and "Powered by GDTF" with the GDTF logo is shown with the search and in
  Settings, as GDTF Share's API rules ask. GDTF files inside an MVR import now give the same shutter,
  wheel and cell data.
- **Aim at a spot.** Tap a lit fixture in the 3D view, then "Aim at a spot" and tap where it should
  point (floor, wall or gear). A fixed fixture is turned there and saved (yaw and pitch, editors). A
  moving head shows the pan and tilt, and the 16-bit DMX values to set on the desk; in a look it also
  points there in the view. "Aim the heads at a spot" in the looks panel points every head of the
  look at one spot.

### More in the 3D view (second review)

- **Head direction and centre** (3D layout > "Head: direction and centre"): pan or tilt the other way,
  and where DMX half points (degrees from the drawn centre), per mode. The drawn head and the tap-to-aim
  DMX readout both use them, so they match a real head that turns the other way.
- **Ranges and cells by hand**: the 3D layout dialog edits the shutter ranges (open, closed, strobe
  with its Hz), colour wheel slots (with split colours), gobo wheel slots, pixel cells (by hand or
  "Fill cells": N cells of a pattern from a channel) and the drawn shape, not only what the QLC+
  library or a GDTF filled.
- **Colour temperature**: a `color_temp` channel (CTC/CTO; DMX 0 = `ctc_from_k`, full = `ctc_to_k`,
  6500 to 2700 K by default) and the white LED's or lamp's own `white_k`. GDTF CTC/CTO and QLC+ CTO/CTC
  mixer channels fill it.
- **Camera**: ready-made spots (from FOH, the audience, the stage, above, left, right; worked out from
  the raised floors, looking up to the middle of the rig, and pulled back on a tall phone screen until
  the stage's width fits) and "Save picture (PNG)" of the view as it is, looking through a camera too.
- **Fixture bodies when dark**: every patched fixture is drawn as its shape (par, moving head, bar,
  strobe), lit or not; a fixture type with a GDTF model is drawn as that model.
- **GDTF 3D models**: a GDTF from an MVR import or GDTF Share brings its geometry tree and glb meshes
  (table `fixture_type_models`, `has_model` on the type; 3ds meshes are skipped). The view fits it in
  the plot item's box, and the parts the GDTF's Pan and Tilt channels name turn with the beam. An
  import fills a model a type lacks; a GDTF Share fill replaces it. The "Models" toggle switches them
  off.
- **Beams stop at gear and people** on the plot (their real size), never at the fixture's own body,
  and with "Shadows" on (per browser) the eight brightest beams cast shadows from gear.
- **Haze**: the cones drift (moving noise) and glow brighter looking into the beam, as haze scatters
  forward.
- **DMX recordings** ("Recordings"): with live light on an editor presses Record; what the Link hears
  on the watched universes is sampled 20 times a second, only changes kept, and saved on the job
  (`lighting_recordings`, gzip'd, up to 15 minutes and 50 per job). Anyone on the job can play one back
  in the view with no desk and no Link; it loops, and nothing is sent to the rig.
- **Tap a fixture** (lit or dark) for its name, type and mode, and its universe and address range. While
  the rig is lit the same panel aims it.
- **Performers as people**: every Performer on the plot is drawn as a 1.75 m person (or the item's
  height) with arms, a face and its name over the head, standing where it is placed. It faces the
  audience when the item is not turned. Its "Role in 3D" (inspector, saved as
  `attributes.performer_role`) sets the pose and what it holds: standing, singer at a mic stand,
  singer with guitar, guitarist, bassist, keys, drummer (seated at a kit) or a host with a handheld
  mic. Light lands on them and they cast shadows, to judge face light. "Look in 3D" (inspector, saved as
  `attributes.performer_look`, every key optional) tells them apart: top and trouser colours, skin
  tone, build, hair style and colour, beard and glasses; height is the item's own height. "Person in
  the mic plan" ties a performer to a name in a list's mic plan (`attributes.micplan_person`:
  `{ list_id, key, name }`) and shows the mic the accepted plan gives them, with "Link this
  channel" when that mic is not one of the performer's channels yet. The Channels section and
  this picker sit together right under the role. Adding any item that has a channel template
  can also take "Channels already in the list" (named rows on no item) instead of new ones.
  A name typed on the plot is kept (the plan name shows beside it); an empty or default name is
  filled from the plan, and accepting a plan no longer renames a performer tied to a person. The
  inspector lists the person's mic per song of the accepted plan, and while the show runs the
  plot badge and the 3D name tag say "Anna · Mic 3" for the running song (from the plan's `live`,
  re-read on `micplan.upsert`). "Add N to the stage plot" on the mic plan's people adds a tied
  performer for everyone not on the plot yet, in a row across the stage.
- **Choir.** A choir is one plot item (`element_type: choir`) with `choir_count` and
  `choir_rows`, drawn in 3D as that many singers in staggered rows (utils/choir.js). Adding one
  asks for the headcount and the mics: one to four area mics (the "choir" channel template) or
  one mic per singer, which the add dialog builds from the headcount.
- **People** (per browser, only when the plot has no performers): stand-in people across the
  downstage part of the stage.
- **On a phone** the looks and aim panels are a sheet under the scene; swipe its bar down to close it.
- The room has a soft sky light, lighter floors and walls, and the floor grid stays under the floors
  (it fades while the rig is lit).

### Smoothness follows the device (Link protocol 41)

Live DMX used to reach the 3D view 10 times a second (Link's monitor tick), which is what made
live light look like 10 frames a second; the view itself always drew at the screen's rate. From
protocol 41 the view asks Link for as many updates a second as its device draws frames (10, 15,
20 or 30, `utils/frameRate.js askRate`, sent as `rate` on `lighting.monitor`; the highest live
request wins when several people watch) and eases each beam over about one update. A frame that
takes too long first lowers the pixel ratio (to 1, or 0.75 on a very dense phone screen), then
drops a detail level. People (performers, a choir, stand-ins) are drawn as one mesh per colour,
and pars of one size or copies of one Stockwire model as one instanced mesh per part, so a
30-singer choir with 24 pars went from about 3,000 draw calls a frame to about 100-200. An older
Link keeps sending 10 a second; rebuild Link (`python build.py`) for more.

### Detail levels

The 3D view draws at High, Medium or Low detail (`utils/frameRate.js DETAIL`), picked under
**Detail** in the view or left on Auto (kept per browser):

| | Shadows | Real lights | People | Most pixels | Models' textures and reflections |
|---|---|---|---|---|---|
| High | 1024 px maps from the 8 brightest beams | 8 | full | the screen's | yes |
| Medium | 512 px maps from the 4 brightest | 8 | choir singers simple | 2× | yes |
| Low | none | 4 | simple | 1.5× | no |

Auto starts from a guess (`startDetail`): a software renderer starts Low, a phone or a machine
with 4 cores or 4 GB or less starts Medium, anything else High, and a big rig (over 60 fixtures,
counting two people as one) one level lower, over 150 two levels lower. While light moves it
follows the frame times (`nextDetail`): down a level when frames still come over 40 ms apart
at the fewest pixels, up a level when they come under 12 ms apart at every pixel the level
allows, until it has once had to go down (so it settles instead of swinging). "Show frame rate"
in the same menu puts a small readout over the scene: fps, level, updates a second, pixel ratio
and draw calls.

A choir item's rows behind the first stand on choir steps 20 cm a row (`choirRisers`), unless
"On choir steps" is turned off on the item (`choir_steps: false`).
