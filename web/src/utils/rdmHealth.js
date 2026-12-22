// What an RDM device says about its own health (Link protocol 38, #398): hours, lamp and status
// messages, as one line for the RDM report and the lamp check. A device that reports none of it
// (most LED fixtures have no lamp; many have no status messages) gives an empty line.
const ACTIVE = new Set(['warning', 'error']);

export function rdmHealth(device, t) {
  if (!device) return { text: '', alert: false };
  const parts = [];
  if (device.lamp_hours != null) parts.push(t('lightingRdm.health.lamp', { h: device.lamp_hours }));
  if (device.lamp_strikes != null) parts.push(t('lightingRdm.health.strikes', { n: device.lamp_strikes }));
  if (device.lamp_state) parts.push(t('lightingRdm.health.lampState', { state: device.lamp_state }));
  if (device.device_hours != null) parts.push(t('lightingRdm.health.device', { h: device.device_hours }));
  const messages = device.status_messages || [];
  for (const m of messages) parts.push(`${m.type}: ${m.text}`);
  return { text: parts.join(' · '), alert: messages.some((m) => ACTIVE.has(m.type)) };
}

// fixture id -> its matched RDM device, from the job's last RDM report.
export function rdmDevicesByFixture(report) {
  const out = {};
  for (const uni of report?.universes || []) {
    for (const f of uni.fixtures || []) {
      if (f.device) out[f.id] = f.device;
    }
  }
  return out;
}
