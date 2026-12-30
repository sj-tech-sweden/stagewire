# Stagewire user guide

This guide is for the people who plan and run shows with Stagewire. It starts with a first job from
start to finish, then explains each part of a job in more detail. To install Stagewire, see
[self-hosting](self-hosting.md) first.

All screenshots are in dark mode. See [Light and dark theme](#light-and-dark-theme) to switch.

## Signing in and roles

The person who installed Stagewire creates the first admin account on the **First-time setup**
page. After that, people join by invite link or single sign-on:

- **Admin settings → Users → Invite user** makes a one-time link for an email address and a role,
  valid for 7 days. Stagewire sends no email, so send the link yourself. The person picks their own
  name and password.
- A forgotten password gets a one-time reset link from the key button on the person's row.
- With single sign-on (**Admin settings → Single sign-on**), people sign in with their company
  account instead.

There are three roles, and they apply to every job on the instance:

| Role | Can |
|---|---|
| Admin | Everything, plus users, single sign-on and integration settings |
| Manager | Create and edit jobs, venues and templates |
| Viewer | Look at everything, change nothing (edit buttons show but are disabled) |

## Your first job

![The job list in dark mode](images/jobs-dark.png)

### 1. Create the job

On **Production jobs**, press **New job** and give it a title, a date and, if you have saved one, a
venue. A venue fills in the room and stage size, the floor plan, the power outlets and any base rig.
To start from an earlier show instead, use the copy button on its row (or **Copy job** inside it)
and choose which parts to bring along.

Inside a job, the tabs are **Stage plot**, **Sound**, **Lights**, **Video**, **Rigging & power**,
**Devices**, **All gear** and **Ready for show**. The row above them holds undo and redo, the
history, **Job details**, import and export, **PDF reports**, **Labels**, **Share crew link**,
**Copy job** and **Keep offline**.

### 2. Draw the stage plot

![The stage plot in dark mode](images/stage-plot-dark.png)

1. **Stage & venue** sets the room and stage size. Without a venue, set them here.
2. **Add** opens the catalogue: instruments, vocals, monitors, speakers, cameras, projectors,
   screens, risers and more. A new item lands in the middle of the stage.
3. Items with a channel template (a drum kit, a vocal mic, a DI) ask which channels they bring.
   The ticked ones go into the input list, numbered after the ones already there, and each item
   shows its channel numbers on the plot.
4. Drag items into place, and select one to edit, rotate or resize it in the inspector.
5. **Show** turns layers on and off: coverage, cables, rigging, outlets, the audience area.
   **3D view** shows the room in 3D. Things with cloth or lacquer, such as drapes, sofas, guitars and
   a drum kit, have a **3D colour** in the inspector.

### 3. Fill in the input list

![The input list in dark mode](images/input-list-dark.png)

On **Sound → Inputs**, every channel has a name, input type, mic or DI, stand, 48V, stereo, colour
and notes. **Add channel** adds one and **Bulk add** adds many at once; **Select rows** edits
several together. **Columns** chooses what the table shows.

The other sub-tabs cover the rest of the sound plan:

- **Console**: the console model, its strips and the fader layout.
- **Buses**, **Stereo links**: outputs, DCAs, FX and links.
- **Soft patch** and the patch buttons on each row: which stagebox socket each channel uses.
  See [patching](patching.md).
- **Link**: push the list to a console through Stagewire Link and Mixing Station.
  See [Mixing Station](mixing-station-integration.md).
- **Mic plan**: who has which mic in which song, from an Ontime rundown.
  See [Ontime mic plan](ontime-mic-plan.md).
- **Receivers**: wireless receivers and frequencies. See [Shure receivers](shure-integration.md).

### 4. Patch the lights

![The fixture patch in dark mode](images/fixture-patch-dark.png)

On **Lights**, **Add fixture** or **Bulk add** adds fixtures with universe, address, type, mode,
location and purpose. **Fixture library** holds the types and their modes (from Stockwire, GDTF
Share, an MVR file or typed in). **Import CSV / MVR** brings in a patch from a lighting design. The
patch warns about overlapping addresses and runs past channel 512.

**Patch for the lighting console** downloads the patch for grandMA3 or QLC+ 5
([details](lighting-console-export.md)). With Link on the lighting network, the tab also checks the
network, reads RDM, sets addresses and identifies fixtures ([details](lighting-network-check.md)).

### 5. Add video, rigging and power

- **Video**: inputs and outputs with their patch chains, cameras, lenses, projectors and screens.
- **Rigging & power**: trusses with their capacity, and the power tree from the mains or a venue
  outlet through distros to every load. Status turns amber at 80 % and red above 100 %.

### 6. Check that it is ready

![Ready for show in dark mode](images/ready-for-show-dark.png)

**Ready for show** lists every problem Stagewire knows about, blockers first: unpatched channels,
DMX clashes, overloaded circuits and so on. **Open** takes you to the place to fix it. **Known,
fine for this show** hides a line you have decided to live with. Nothing here changes the plan by
itself.

### 7. Share it with the crew

- **PDF reports** makes the stage plot, input list, patch sheets, fixture patch and other reports,
  with your company's letterhead. Report layouts are edited on the **Reports** page.
- **Share crew link** makes a read-only link to the crew view, with a QR code for phones. Anyone
  with the link can open it without an account. Links expire after 24 hours by default and can be
  revoked.
- **Labels** opens the label page of the job, also reached from **Labels** in the menu without a job (then
  the editor previews with examples and cannot print). Pick a design, the devices, cables or channels to
  print, and print straight to a Brother QL from Chrome or Edge over USB, or with the print window of
  the browser. Once the printer is connected the dialog shows the roll that is loaded (continuous or
  die-cut) and can fit the design to it. The ready-made designs include the box label with a QR code
  to the crew view and the port strip for a stagebox. The editor makes labels of any size for the
  devices, the cables and the channels, and for the whole job, such as a strip for the console. They
  can show the job's venue, dates and customer, what a cable carries and both its ends, the sockets
  of a box, the DMX or IP address of a device, and the microphone, stand and performer of a channel.
  A label can also have frames, white letters on black and your own pictures. A saved design is there
  for everyone, in every job.
- **Displays** sends a view to screens on stage or at FOH. Open `/display` on the screen's browser
  and pair it with the code it shows. See [display screens](displays.md).
- **Keep offline** keeps the job's latest copy on this device to read without network. Jobs within
  10 days of their date and the last 5 opened are kept anyway.

## Working together

Everyone who has a job open sees changes from the others as they happen; there is no save button.
If two people change the same thing at once, Stagewire merges the two edits and asks only about
fields you both changed. Undo and redo work per job, and the history button shows who changed what.

If the network drops, a banner says so. Stagewire reconnects by itself and loads what changed.

## On a phone or tablet

![The input list on a phone](images/phone-input-list-dark.png)

Stagewire is a web app you can install: in the browser's menu, choose **Add to Home Screen**
(Safari) or **Install app** (Chrome, Edge). On a phone, tables become cards, the job's toolbar folds
into the **⋮** menu, and every action is still there.

## Light and dark theme

Stagewire follows the device's light or dark setting until you choose. The theme switch is in the
top bar on a computer and in the **⋮** menu on a phone:

- **Light** or **Dark** keeps that theme.
- **Auto** follows the device again, and changes with it.

The choice is saved in that browser, so each device can have its own. The crew view opened from a
share link is always dark, so it reads well in a dark venue.

The language (English or Swedish) is next to it. It is saved on your account and follows you to
other devices. An admin sets the default for new users under **Admin settings → Company**.

## Venues

**Venues** in the side menu is a shared library of rooms. A venue has a size, a stage inside it, a
floor plan image, roofs and floors for the 3D view and acoustics, power outlets and a base rig of
gear that is always there. Assigning a venue to a job copies its values into the job, so editing
the venue later does not change old jobs by accident; the venue's **update jobs** actions push
changes on purpose.

## Integrations and Link

Admins set up integrations under **Admin settings**:

- **Stockwire integration**: the rental system's API URL and key. Jobs can then link to a Stockwire
  job, take gear from it and ask for gear to be added.
- **NetBox integration**: documents a job's devices and cables in NetBox.
- **GDTF Share**: your organisation's GDTF Share login, for fixture types with all their modes.
- **Channel templates**: which channels each plot item brings.

**Stagewire Link** is installed on the venue laptop and registered under **Sync utilities** in the
side menu. See [its README](../tools/stagewire-link/README.md).

**Stagewire Console**, the lighting console program, takes a job's fixtures and trusses from here, sends
back what was changed at the desk, and lights the 3D view while it runs. When the same thing was changed in
both places, the console asks which one to keep. What it sends is one step in the job's history. It also fills in the
3D layout of modes that have none, so that **Live light** can show them. A layout that is there stays, unless you
changed or reset the type in the console, which says so first. Choose StageWire in its menu and type this site's address. A page opens
here with a code: check that the console shows the same one and choose **Allow**. A fixture you made in the
console can be sent here too. It then shows under **Your own fixtures** in the **Fixture library** of every job and venue.

Your user menu has **Signed-in devices**: every browser and program where your account is signed in, Stagewire Console included. Sign out one you don't use any more, or one on a laptop that went missing. It stops working at once.

**Live light** in the 3D view needs to know what each channel of a fixture does, its **3D layout**. Stagewire fills that in
when it knows the maker, model and mode. The line above the 3D view names the fixtures that are left. Choose **Open fixture
library** there, then search for the fixture under **Fill 3D layouts from the QLC+ library**, or press **3D layout** beside the
mode and set the channels yourself. You need to be a manager or admin for this.

## Reference

How each part works in more detail.

### Venues and speaker coverage

- **Venues** are a shared library (`/venues`): a venue has a size, a stage rectangle
  inside it and an optional floor-plan image. Assigning one to a job copies those
  values onto the job, so later edits to the venue do not change jobs by accident.
  Use the venue's "update jobs" actions to push changes to all jobs or to jobs created
  since the last push.
- The stage plot draws the venue as its canvas. The stage can be dragged within the
  venue, and elements and cables stay positioned relative to the stage.
- Speakers (`speaker_main`, `speaker_sub`, `speaker_delay`, and `monitor`) carry a
  horizontal coverage angle and throw distance, and can link to an output patch point.
- **Sound coverage** on the stage plot draws each speaker's sector and a covered/gap
  overlay. The grid comes from `GET /api/v1/jobs/{job_id}/coverage?cell_cm=25`.
- **Camera coverage** and **Projector coverage** have their own toggles. The choice of
  **Range** (widest and narrowest ends of a zoom) or **Chosen focal** is remembered in
  the browser with the three toggles, so it survives reloads on that browser.

### Cameras and lenses

- A camera device holds its sensor width (mm), focal range (shortest and longest, mm)
  and an optional **recommended** maximum distance (m). A lens device holds only the
  focal range. A camera with an integrated lens takes everything from one product or
  from the camera device itself.
- The sensor width can be calculated from an aspect ratio (for example `16:9`) and a
  diagonal in mm or inches, with fractions accepted (`7/8`, `1 1/2`, `1/4.7`). Common
  sensor sizes are presets; the Panasonic 1/4.7 3MOS preset is an estimate until a
  datasheet value is entered.
- Placing a camera on the plot creates a camera device, or a new one from the element
  editor (named in a dialog). Camera values come from Stockwire when the product has
  them (`cam_sensor_width_mm`, `lens_focal_length_min/max_mm`, `cam_max_distance_m`),
  otherwise from the device. The field of view is horizontal:
  `2 × atan(sensor ÷ (2 × focal))`.
- The view runs to the venue wall. The recommended maximum distance is drawn as a
  dotted outline; it is not a hard limit.

### Projectors and screens

- A projector device holds its throw ratio range (distance ÷ image width, shortest and
  longest, as usually given in specifications) and an optional image aspect ratio
  (16:9 by default).
- A **screen** is a plot object drawn as a thin line; its height is vertical and only
  used for the fit. A projector targets the nearest screen that sits inside its throw
  angle; otherwise it throws to the venue wall.
- The projector cone's image width at the screen is distance ÷ throw ratio. The zone is
  green when the image can fill the screen, amber when the projector is too close or
  too far.
- Projectors take their signal from a **video output chain** (for example from a
  switcher or computer), never from an input chain.

### Video inputs, outputs and chains

- Video inputs and outputs are lists per job, edited inline or in a dialog. Each has a
  **patch chain** of devices, and each step records the output port it takes from
  (`OUT 3`) and the input port it feeds (`HDMI 1`).
- Output chains can **split**: a step can take its signal from any earlier step, so one
  switcher output can feed several devices, and a passthrough can feed further devices.
  Input chains are straight lines.
- The **signal flow** dialog draws the chain as a tree, with the ports on each line.
- In a patch step, typing the name of an existing device chooses it; a device created
  from a step is chosen at once.

### Lighting: DMX fixture patch

- The fixture patch is one row per fixture: universe, DMX address, fixture type, channel
  mode, footprint (channels), location or truss position, gel or colour, purpose and notes.
  Open it from the job's **Lights** tab, next to Sound, Video and Rigging & power.
- A fixture type can be added from a **Stockwire** fixture product (**Add type from
  Stockwire**): its name, maker, all its channel modes and its weight are copied in.
  Importing the same product again updates that type. See
  [the Stockwire integration spec](stockwire-integration-spec.md) §3.9.
- **Your own fixtures** in the fixture library are the ones made in Stagewire Console. They are shared by
  all jobs and venues. **Add** copies one into this job with its modes and 3D layouts, so a later
  change to the fixture does not change a job that uses it until you add it again.
- A fixture takes a **fixture type** from the job's library and one of its **channel modes**.
  Typing a new name in either box adds it to the library; the mode's footprint sets the
  fixture's footprint. A type can have several modes, and an MVR import keeps every mode
  its GDTF file defines. A type also holds a manual weight and power, used for loads on the
  rigging tab when the device gives no value.
- Before saving, the address field warns when the fixture's run would share channels with
  another fixture in its universe, or run past channel 512. The **Pick from grid** popup
  shows the same: the run is drawn in place, clashing channels are red, and the fixture's
  current address is outlined in amber while you choose.
- The fixture patch is reported from the **Reports** page like any other report
  (`lighting.fixture-patch`).
- A row can be linked to a fixture device by typing its name. Typing a new name creates
  the device. The device's fixture type, mode, footprint and gel fill empty row fields.
- The patch flags a **DMX overlap** when two fixtures in the same universe share a channel,
  and **past channel 512** when a footprint runs beyond its universe.
- **Import** reads a CSV (one row per fixture, headers as on the patch sheet; `;` or `,`
  separators) or an MVR file (My Virtual Rig, exported by Capture 2021 or later, MA,
  Vectorworks or WYSIWYG). From MVR the address, position (its truss or position name, or
  coordinates), mode and footprint come from the scene and the GDTF file it names. Imports
  replace the fixtures of an earlier import unless that is switched off.
- Weight and power are device values for rigging and power planning. A Stockwire product
  value (`weight_kg`, `power_consumption_watts` on the product) overrides the value entered
  on the device, field by field; see [the Stockwire integration spec](stockwire-integration-spec.md) §3.8.

### Rigging & power

- The **Rigging & power** tab is shared by sound, video and lighting. Trusses (hanging
  points) have a weight capacity.
- **Power is a tree.** The top is a source: mains (a CEE or Socapex feed) or a **venue
  outlet** saved on the venue. Distros and breakouts hang below it. Each node has a feed
  connector and a list of outputs (connector, count, and optionally one phase L1-L3). A child
  plugs into an output of the same connector, so a 32 A three-phase feed cannot go straight
  into a Schuko outlet: it needs a distro in between. An output cannot take more children and
  loads than it has.
- Connectors that are checked: Schuko 16 A, CEE 16 A (1- and 3-phase), CEE 32, 63 and 125 A
  three-phase, powerCON, powerCON TRUE1 and Socapex (six 16 A circuits).
- A fixture or plot element plugs into an output of a node, with its connector. Its
  watts go to that output's phase, or are shared over L1-L3 when the output has no phase.
- Amps per phase are watts over 230 V. A node's status is OK below 80 % of its rating
  (its own rating, or its feed connector's amps), warn from 80 %, and over above 100 %.
  Switching a source off marks everything below it as unpowered.
- Venue outlets are saved per venue (with a connector and a stage plot position); a job's
  source can be tied to one of them.
- The summary shows the weight on each truss against its capacity, the amps and status of
  every node, and the power status of every load.
- On the stage plot, the **Power tree** layer draws each placed power node in its status colour
  with its feeds and loads, and the **Rigging** layer draws trusses and hang points where they
  hang (drawn with the plot's Rigging tool), coloured by load against capacity, with a tie to
  each hung load. The 3D view hangs trusses at their trim height, and the stage plot report can
  print both layers.

### Cables and cableways

- Cables are derived from the sound and video chains, from speaker outputs, and from
  video output chains. Each cable is routed over cableways when that saves distance,
  around the audience area unless the detour is much longer, and can be fixed with
  manual waypoints or hidden.
- Cables are grouped by length class and by connector, with a CSV export.

### DMX cables and power outlets on the stage plot

- The DMX chain of each universe is drawn as dashed lines between the devices on the plot,
  coloured by universe: from the console to the first steps, and from each step to the steps
  it feeds. A line is drawn only when both devices have an element on the plot.
- A line follows its ends: turning off the **stage** category hides the fixtures and their DMX
  lines together. There is no separate DMX toggle.
- Venue power outlets are drawn as **PWR** markers at their saved place on the plot, when the
  job has a venue. Drag a marker to move it; the position is saved on the venue, in the same
  plot coordinates as the elements. The **Power outlets** toggle hides them.
