# Stagewire

Stagewire plans live shows for sound, lighting and video crews. One job holds the stage plot, the
input list and patch, the fixture patch, video chains, rigging and power, and the paperwork that
comes out of them. Everyone on the crew works on the same job at the same time, from a laptop,
tablet or phone, and the small **Stagewire Link** app carries the plan to the mixing console and
the lighting network at the venue.

![The stage plot of a job in dark mode: a band with drums, bass, guitar, keys, vocals and wedges, each item showing its channel numbers](docs/images/stage-plot-dark.png)

Stagewire is self-hosted: each company or crew runs its own instance. It works in English and
Swedish, in a light or dark theme, and installs as an app (PWA) on phones and tablets.

## What it does

### Stage plot

Draw the stage and venue to scale and place instruments, mics, wedges, speakers, cameras,
projectors and fixtures from a built-in catalogue. An item can bring its channels with it: drop a
drum kit and its kick, snare, toms and overheads land in the input list, numbered in order. Layers
show speaker, camera and projector coverage, cable runs, DMX lines, the power tree and rigging,
and a 3D view shows the whole room.

### Sound: input list, patch and console

![The input list in dark mode, with channel names, mic models, stands and 48V](docs/images/input-list-dark.png)

- Input list with mics, stands, 48V, stereo links, colours and notes; buses, DCAs and FX.
- Patch from source to stagebox socket to console, with soft patch and dSnake chains, and a ripple
  patch that renumbers safely.
- Console profiles and exports, and live sync with the console through Mixing Station via Link.
- Wireless: frequency plans from Shure Wireless Workbench and live receiver status through Link.
- Mic plan per song from an Ontime rundown, with person presets for singers' EQ and dynamics.

### Lights

![The fixture patch in dark mode: fixtures with universe, address, type, mode and footprint](docs/images/fixture-patch-dark.png)

- Fixture patch per universe with overlap and past-512 checks, a fixture library, CSV and MVR import,
  and GDTF fixtures from GDTF Share.
- Patch exports for grandMA3 (MVR) and QLC+ 5.
- Through Link: Art-Net / sACN network check, RDM check, setting a DMX address, identifying a
  fixture, lamp check, live DMX levels and live light in the 3D view.

### Video, rigging and power

- Video inputs and outputs with patch chains (with ports and splits), signal flow, cameras and
  lenses, projectors and screens.
- Rigging & power, shared by every department: trusses with load capacity, and a power tree from
  mains or a venue outlet through distros to every load, with amps per phase.

### On show day

![Ready for show in dark mode: every known problem in the job, with a link to where it is fixed](docs/images/ready-for-show-dark.png)

- **Ready for show** lists every known problem in the job, blockers first, with a link to where it
  is fixed.
- **Share crew link**: a read-only crew view for anyone with the link, no login needed. A QR code
  opens it on a phone.
- **Labels** for stageboxes, cables and channels on Brother QL label printers (or any printer), and an
  editor for your own labels, also outside a job, with the job, both ends of a cable and QR codes.
- **Displays** turns any browser on a stage monitor or FOH tablet into a screen that shows what you
  send to it.
- **PDF reports** for the stage plot, input list, patch, fixture patch and more, with your letterhead.
- **Keep offline** keeps a job readable on a phone with no network.

### Venues and jobs

Save venues once (size, stage, floor plan, power outlets, base rig) and use them for new jobs.
Copy an earlier job to start the next one. Every change is in the job's history and can be undone.

<img src="docs/images/phone-input-list-dark.png" alt="The input list on a phone in dark mode" width="260" align="right">

### Works on a phone

The same app runs on a phone or tablet: tables become cards, toolbars fold into menus, and changes
from the rest of the crew arrive live.

<br clear="right">

## Stagewire Link

Link is a small app for the venue laptop. It connects out to your Stagewire over a WebSocket (no
ports to open at the venue) and talks to the local gear:

- **Mixing Station**: channel names, colours, patch, phantom power, stereo links, DCAs, buses and
  meters, for the consoles Mixing Station supports.
- **Ontime**: the running song drives the mic plan.
- **Shure** wireless receivers.
- **Video** devices through hyperdeck-tools.
- **Lighting network**: Art-Net / sACN and RDM.

Download it from the [releases page](https://github.com/sj-tech-sweden/stagewire/releases), then
register it under **Sync utilities** in Stagewire. See
[`tools/stagewire-link/README.md`](./tools/stagewire-link/README.md).

## Integrations

| Integration | What it gives you | Set up under |
|---|---|---|
| Stockwire Rental | Gear lists, job and product links, weights and power from the rental system | Admin settings → Stockwire integration |
| NetBox | Devices and cables documented in NetBox | Admin settings → NetBox integration |
| GDTF Share | Fixture types with their modes, from your organisation's GDTF Share login | Admin settings → GDTF Share |
| Single sign-on | Sign in with Microsoft Entra ID, Google, Keycloak, Authentik and other OIDC or SAML providers | Admin settings → Single sign-on |

## Getting started

1. **Install it.** You need a Linux server with Docker and a domain name. Follow
   [`docs/self-hosting.md`](./docs/self-hosting.md): copy the files in [`deploy/`](./deploy), fill
   in `.env` and run `docker compose up -d`. Caddy gets the HTTPS certificate by itself.
2. **Create the admin account.** The first visit to your domain shows **First-time setup**.
3. **Invite your crew.** Under **Admin settings → Users**, **Invite user** makes a link you send
   yourself (Stagewire sends no email). Roles: admin, manager (edits jobs) and viewer (read only).
4. **Make a job** and start with the stage plot or the input list.

The [user guide](./docs/user-guide.md) walks through a first job step by step.

### Light and dark theme

Stagewire follows your device's light or dark setting by default. To choose, use the theme switch
in the top bar (the sun and moon icon). On a phone it is in the **⋮** menu. Pick **Light**, **Dark**
or **Auto** (follow the device). The choice is kept in that browser. Every screenshot here is in
dark mode.

## Documentation

For users and admins:

- [User guide](./docs/user-guide.md): a first job, and how each part of a job works
- [Self-hosting](./docs/self-hosting.md): install, users, updates, backups and restore
- [Stagewire Link](./tools/stagewire-link/README.md): install, settings and plugins
- [Mixing Station](./docs/mixing-station-integration.md), [Ontime mic plan](./docs/ontime-mic-plan.md),
  [person presets](./docs/person-presets.md) and [Shure receivers](./docs/shure-integration.md)
- [Lighting network check](./docs/lighting-network-check.md) and
  [patch for the lighting console](./docs/lighting-console-export.md)
- [Display screens](./docs/displays.md)
- [Hardware test checklist](./docs/hardware-test-checklist.md)

For developers:

- [Development](./docs/development.md): run it locally, ports, tests
- [Architecture](./docs/architecture.md), [patching model](./docs/patching.md),
  [stage plot presets](./docs/stageplot-presets.md), [roofs and floors](./docs/surfaces.md),
  [dSnake](./docs/dsnake.md) and the [Stockwire integration spec](./docs/stockwire-integration-spec.md)
- [`AGENTS.md`](./AGENTS.md): contributor and LLM agent guidelines
- [`ROADMAP.md`](./ROADMAP.md): open, on-hold and won't-do items

## License

See [LICENSE](./LICENSE).
