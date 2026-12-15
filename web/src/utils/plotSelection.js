import { elementChannelIds, elementLinks, legacyId } from './graphLegacy';

// Shared selection between the stage plot and the channel list (issue #324). Pure helpers over the
// graph store's devices/edges so they can be unit tested (e2e/unit/plotSelection.spec.ts); the
// state itself lives in stores/selection.js.
//
// Ids: a plot element stores its channels by *legacy* id (`linked_channel_ids`, see
// graphLegacy.elementChannelIds), while the list editor and the canvas work with graph node ids.
// Everything returned here is a node id, so callers never have to think about legacy ids.

// Which channels each plot element owns, and the element that owns each channel, by node id.
// The element's own attributes keep the channel order (the first is the main one); an element whose
// attributes carry none (an import that only drew link edges) falls back to its channel link edges,
// the same rule as graphLegacy.elementFromNode. A channel belongs to one element at most (the server
// refuses a second link), so `ownerOf` is a plain map.
export function channelLinkIndex(devices, edges) {
  const channelByLegacy = new Map();
  for (const d of devices) if (d.kind === 'channel') channelByLegacy.set(String(legacyId(d)), d.id);
  const links = elementLinks(edges || []);
  const channelsOf = new Map();
  const ownerOf = new Map();
  for (const d of devices) {
    if (d.kind !== 'plot_element') continue;
    let ids = elementChannelIds(d.attributes);
    if (!ids.length) {
      const own = links.get(d.id) || {};
      ids = [...new Set((own.channels || (own.channel ? [own.channel] : [])).map(String))];
    }
    const nodes = ids.map((id) => channelByLegacy.get(id)).filter(Boolean);
    channelsOf.set(d.id, nodes);
    for (const id of nodes) if (!ownerOf.has(id)) ownerOf.set(id, d.id);
  }
  return { channelsOf, ownerOf };
}

// The other leg of a stereo channel in the same list, or null. The console link (job lists,
// `stereo_partner_id`, a node or legacy id) wins; otherwise the `stereo` flag with `stereo_channel`
// (the partner's number), the same two rules as workspace.stereoView, except that here the partner
// must point back.
export function stereoPartnerId(channel, devices) {
  const attrs = channel?.attributes || {};
  const sameList = (d) => d.kind === 'channel' && d.id !== channel.id && d.attributes?.list_id === attrs.list_id;
  if (attrs.is_stereo_linked && attrs.stereo_partner_id) {
    const want = String(attrs.stereo_partner_id);
    const partner = devices.find((d) => sameList(d) && (d.id === want || String(legacyId(d)) === want));
    if (partner) return partner.id;
  }
  // both legs must point at each other: a stale `stereo_channel` left on one channel (its old
  // partner since re-paired) must not light, or pick the item of, an unrelated channel
  if (attrs.stereo && attrs.stereo_channel) {
    const partner = devices.find(
      (d) =>
        sameList(d) &&
        d.attributes?.channel_number === attrs.stereo_channel &&
        d.attributes?.stereo &&
        d.attributes?.stereo_channel === attrs.channel_number,
    );
    if (partner) return partner.id;
  }
  return null;
}

// The channel rows to light up: the element's channels (in its order) plus the picked row, each
// with its stereo partner, so selecting a keyboard that owns only "Keys L" still lights "Keys R".
// Ids that are no longer channels in the graph (deleted live by a co-editor) drop out.
export function litChannelIds({ elementId = null, channelId = null }, devices, edges) {
  const byId = new Map(devices.filter((d) => d.kind === 'channel').map((d) => [d.id, d]));
  const base = [];
  if (elementId) base.push(...(channelLinkIndex(devices, edges).channelsOf.get(elementId) || []));
  if (channelId) base.push(channelId);
  const out = [];
  const seen = new Set();
  const add = (id) => {
    if (!id || seen.has(id) || !byId.has(id)) return;
    seen.add(id);
    out.push(id);
  };
  for (const id of base) {
    add(id);
    if (byId.has(id)) add(stereoPartnerId(byId.get(id), devices));
  }
  return out;
}

// The element a channel row belongs to: its own owner, else its stereo partner's (an item that
// owns one leg of a pair is still "the item" for the other leg).
export function elementOfChannel(channelId, devices, edges) {
  const { ownerOf } = channelLinkIndex(devices, edges);
  if (ownerOf.has(channelId)) return ownerOf.get(channelId);
  const channel = devices.find((d) => d.id === channelId);
  const partner = channel ? stereoPartnerId(channel, devices) : null;
  return (partner && ownerOf.get(partner)) || null;
}
