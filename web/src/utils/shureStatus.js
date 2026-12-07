// Helpers for the read-only Shure receiver status view (issue #198, phase 4).
// Link reports GROUP_CHAN as ONE combined string (e.g. "G:12"), not separate
// GROUP / CHANNEL GETs, so the split is a presentation concern. Keeping it here means the
// live job-room reading and the snapshot saved into attributes.shure.observed agree.

export function splitGroupChannel(raw) {
  const text = String(raw ?? '').trim();
  if (!text) return { group: '', channel: '' };
  // "G:12", "G 12", "G-12", "G.12" -> group "G", channel "12". A bare "12" is a
  // channel with no group; anything else is kept verbatim as the channel.
  const match = text.match(/^([A-Za-z]+)\s*[:.\-\s]\s*(.+)$/);
  if (match) {
    return { group: match[1].trim().toUpperCase(), channel: match[2].trim() };
  }
  return { group: '', channel: text };
}

// Shape one per-channel row from Link's shure.status into the panel's view model.
// `audio_lvl` / `rf_lvl` are 0-ish meter values, not dB; they are shown as-is.
export function shureChannelRow(channel = {}) {
  const { group, channel: chan } = splitGroupChannel(channel.group_channel);
  return {
    ...channel,
    channel: Number(channel.channel) || 0,
    group,
    channel_number: String(channel.channel_number ?? chan ?? ''),
    frequency_mhz:
      channel.frequency_mhz === null || channel.frequency_mhz === undefined
        ? null
        : Number(channel.frequency_mhz),
    audio_lvl: channel.audio_lvl ?? null,
    rf_lvl: channel.rf_lvl ?? null,
    chan_name: String(channel.chan_name || ''),
    encryption: !!channel.encryption,
    dante: !!channel.dante,
  };
}

// Shape the whole job-room report. `extra="allow"` on the server schema means newer Link
// builds may add fields; spread first so they survive, then normalise the known ones.
export function normalizeShureStatus(payload = {}) {
  const receivers = (payload.receivers || []).map((receiver) => ({
    ...receiver,
    device_id: String(receiver.device_id || ''),
    reachable: !!receiver.reachable,
    model: String(receiver.model || ''),
    rf_band: String(receiver.rf_band || ''),
    firmware: String(receiver.firmware || ''),
    ip: String(receiver.ip || ''),
    error: String(receiver.error || ''),
    channels: (receiver.channels || []).map(shureChannelRow),
  }));
  return {
    receivers,
    names: payload.names || [],
    error: String(payload.error || ''),
    updatedAt: Date.now(),
  };
}

// The payload for POST .../shure-observed: a snapshot of ONE receiver's live reading.
// Only fields the operator can see are saved; `observed_at` is added by the server.
export function shureObservedSnapshot(receiver) {
  return {
    device_id: receiver.device_id,
    ip: receiver.ip,
    reachable: receiver.reachable,
    model: receiver.model,
    rf_band: receiver.rf_band,
    firmware: receiver.firmware,
    error: receiver.error,
    channels: receiver.channels.map((channel) => ({
      channel: channel.channel,
      frequency_mhz: channel.frequency_mhz,
      group_channel: channel.group_channel || '',
      group: channel.group,
      channel_number: channel.channel_number,
      audio_lvl: channel.audio_lvl,
      rf_lvl: channel.rf_lvl,
      chan_name: channel.chan_name,
      encryption: channel.encryption,
      dante: channel.dante,
    })),
  };
}
