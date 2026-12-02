# dSnake chains (issue #194)

Allen & Heath **dSnake** is a point-to-point, daisy-chained 48 kHz link over shielded Cat5e (EtherCon),
not a switched network. A console's dSNAKE/SLink port feeds one stagebox; that stagebox's EXPANDER port
can feed the next; a MONITOR port can feed a personal monitor system (ME). This document describes what
Stagewire models, resolves and checks. Code: `api/app/domains/audio/dsnake.py` (pure, no database),
`api/app/domains/graph/router.py` (`GET .../graph/dsnake`, cable validation), the soft patch and the
Link snapshot, and `web/src/components/DsnakeChains.vue` (Sound tab, Patch section).

## What already existed, and what this adds

Already there: ports with direction / connector / channel count / interface label, `data` edges
between devices, the quick-connect (`connect-stagebox`, including a stagebox into another stagebox's
expander), generic cycle and port-in-use checks, per-console `expansion_ports` limits, and a rough
chain walk for Link. New: explicit port roles, cable length, a real chain resolver with cumulative
offsets (replacing the rough walk), dSnake-specific validation, and the chain view.

## Model

- **Port role** (`ports[].role`, optional, additive; ports are JSON so no migration):
  `uplink` (attaches a box to its parent: a stagebox's dSNAKE port, an ME's input), `downlink` (offers
  a chain: a console's dSNAKE/SLink port, a stagebox's EXPANDER) and `monitor` (feeds a personal
  monitor). In the issue's words: host/in = `uplink`, expander/out = `downlink`, ME/monitor = `monitor`.
  When absent the role is inferred from the graph's existing cabling convention (signal flows from the
  box to the console: the box's end is an `out` port, the parent's an `in` port; a console's dSnake port
  is a downlink; a label containing "monitor" is a monitor). A label such as "dSnake Expander" is
  **not** a role: on a box it names which console interface its uplink goes to. There is no role
  selector in the port editor yet; set `role` through the API if inference is wrong.
- **Hop** = one cable, an edge between two dSnake-family ports (connector `dsnake`/`slink`, or a label
  saying so). Cable metadata: `cable_label` (cable / asset reference), `notes`, and
  `attributes.length_m` (metres; `null` clears it).
- A box's **inputs/outputs** are its non-network audio sockets (a network port is the link, not a
  socket).

## Resolving the chain

`resolve_chains` builds one chain per console dSnake port that has a cable. Boxes are listed in cable
order, depth first: a box takes the next free slice of the stream (`in_offset` / `out_offset` = what
everything before it uses) and the boxes behind *its* expander continue from there. A console's second
dSnake port starts its own chain, numbered from 1. A personal monitor (ME) on a monitor port is an
endpoint and adds no sockets. Either drawing direction of a cable works. Example: console, AR2412
(24 in / 12 out), AB168 (16 / 8) behind it: AR2412 In 1-24, AB168 In 25-40, Out 13-20.

`dsnake_index(chains, device, socket, direction)` turns a physical socket into its stream index. It is
used by the **soft patch** (each socket carries `dsnake_index` / `dsnake_chain`) and by the **Link
snapshot** (`patch_base`, replacing the earlier flat estimate wherever the resolver knows the box).

## Validation

| Code | Severity | Meaning |
|---|---|---|
| `dsnake_loop` | error | a cycle in the chain (a box with two cables upward counts) |
| `dsnake_port_in_use` | error | a dSnake port has more than one cable (point-to-point) |
| `dsnake_role_mismatch` | error | explicit roles that cannot pair, or two consoles |
| `dsnake_no_expander` | error | something chained behind a port declared an uplink |
| `dsnake_inline_switch` | error | a switch/router (kind `network`/`switch`/`router`) in the path |
| `dsnake_bad_length` | error | a cable length that is not 0 to 1000 m |
| `dsnake_capacity_in` / `_out` | warning | a chain over the console's input/output limit |
| `dsnake_cable_length` | warning | a hop over 100 m |

**Errors block a new cable** (422 with the reasons) on `POST .../edges` and `connect-stagebox`, and
"connect anyway" does not override them. **Warnings never block**: a show can knowingly run near a
limit; they are listed by `GET .../graph/dsnake` and in the UI. Limits: the console's own
`expansion_ports` dSnake entry (the channel list's console profile, e.g. GLD 48 in / 24 out), otherwise
the A&H default of **40 in / 20 out**; the report says which one applied (`limits[console].source`).

## API

`GET /jobs/{job_id}/graph/dsnake` returns `chains` (hops with `in_range`/`out_range`, totals,
monitors), `issues` (`code`, `severity`, `message`, `edge_id`, `device_id`), `limits` and
`cable_warn_m`. `PATCH .../edges/{id}` with `attributes: {length_m: 80}` / `cable_label` sets the
cable data (a bad length is a 422).

## UI

Sound tab, console panel, Patch section, under the stagebox quick-connect: **dSnake chain** card.
Per chain: the console port, In/Out totals against the limit, each box with `In: dSnake 25-40` /
`Out: dSnake 13-20` (In = a box's mic inputs, stage to console; Out = its returns), editable cable
length and cable/asset label, and a disconnect button (with confirmation). Errors and warnings are
listed above the chains. It re-reads on every graph change, so a second person's edits appear live.
Stacks on a phone (fields wrap, tap targets are standard Quasar sizes).

## Device editor: dSnake links

In *Edit device*, dSnake links have their own section, in plain words, instead of a generic connector
row (direction / connector / name / count). Each link is one card: **what is this link for?** (to the
console or the box before it = `uplink`; expander for the next box = `downlink`; monitor feed for an ME =
`monitor`; a console only offers *Port for a stagebox chain* and *Monitor*), its name on the box, the
longest cable, a sentence saying what to cable to it, and the **channels over the link, always shown and counted per direction as seen from the console**: *Inputs: stage to console* (microphones) and *Outputs: console to stage* (returns). These numbers place each box's sockets on the stream and feed the capacity check; they are **not** soft-patch targets. You patch to the box's own inputs and outputs (its XLR rows), never to a dSnake channel (a console never offers its dSnake ports; a box with sockets of its own never offers its link's channels). Only a box with no sockets of its own, defined just by its dSnake counts, uses those channels as its inputs and outputs. New links are named from what the device already has: a console's first dSnake port is "dSnake", its second "dSnake Expander" (a monitor feed does not count); a box names links by kind. Three buttons add a link of each kind. The
generic list no longer shows dSnake rows and the generic "dSnake" chip is gone. A link is stored as an
`in` and an `out` port (so the box can always be cabled by its out port) carrying the role, name, limit and its own channel count each.

## Stockwire catalog (stockwire-rental)

The catalog defines the same capabilities so a device made from a product arrives set up:
`specs.stagebox.digital_io[]` and `specs.mixer.expansion_ports[]` take `role` and `max_cable_m`;
`specs.device_class` (`stagebox` / `mixer` / `personal_monitor`) says what the product is. Importing a
product (`product_io_specs`) carries role and limit onto its connector groups and the class picks the
device type (stagebox: digital when it has a digital transport; mixer; a personal monitor keeps its
guessed type and works through its uplink port). Unknown values are dropped, never an error.
**Refresh from Stockwire** (dSnake card, `POST .../graph/dsnake/refresh-from-stockwire`) fills the same
blanks on devices that were added earlier: it only fills missing roles/limits on ports that match by
direction, connector and name, never overwrites a hand-set value, and adds or removes no ports. The quick
connect now prefers explicit roles (a box links by its uplink, a cascade attaches to the target's
downlink) regardless of port order.

## Not covered

Device-side `dsnake_expandable` capability per model (an
unsupported expander is only detected when a port is explicitly an uplink); outputs of consoles with
several simultaneous dSnake remotes beyond the per-port chains described here.
