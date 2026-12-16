# Lighting network check (Link protocol 34)

A read-only check on the **Lights** tab: Stagewire Link listens to the venue's lighting network for a
few seconds and Stagewire compares what it heard with the job's universes and fixture patch. Link
never sends DMX for this, so running the check cannot change what any fixture does.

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
  404 for an unknown Link, 409 when it is offline or older than protocol 34.
- Server to Link: `lighting.scan` `{request_id, job_id, universes, seconds, context}`. `context` is
  signed (HMAC with the server's JWT secret over request, job, Link and numbering) and Link echoes it,
  so any API worker can trust the job id in the reply without shared state, and a Link can only report
  into a job it was asked about.
- Link to server: `lighting.scan.result`. Server to the job room: `lighting.network.result` (realtime
  only; nothing is stored, the check is simply run again).
