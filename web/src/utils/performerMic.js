// A stage-plot Performer tied to a person in a mic plan (attributes.micplan_person, see
// components/inspector/PerformerMicPlanLink.vue) and the mics that plan gives them: per song in the
// inspector, and the one they hold in the running song on the plot and in the 3D view
// ("Anna · Mic 3"). Pure functions over the plan read model (api/app/domains/micplan/service.py
// read_state: `overview` from the accepted plan, `live` from the song Link reports).

// The same identity rule as micplan/parsing.py person_key: trimmed, spaces collapsed, any case.
export const personKey = (name) => String(name ?? '').trim().replace(/\s+/g, ' ').toLowerCase();

// a cell or live mic may name several people sharing it ("Anna, Bo")
const names = (text) => String(text ?? '').split(/\s*[,&/+]\s*|\s+och\s+|\s+and\s+/i).filter(Boolean);
const holds = (text, key) => names(text).some((n) => personKey(n) === key);

// How a mic is called: its channel label ("Mic 3", "Vox Anna"), else its number
export function micName(mic) {
  if (!mic) return '';
  const label = String(mic.label ?? '').trim();
  return label || (mic.number != null ? `Ch ${mic.number}` : '');
}

// The link on a performer element node, or null
export function micplanPerson(node) {
  const link = node?.attributes?.micplan_person;
  return link && link.list_id && link.key ? link : null;
}

// Per song of the accepted plan, the mic(s) this person is on: [{ event_id, title, cue, mics }]
// (`mics` empty in a song they are not on a mic). Empty until a plan has been accepted: a
// suggestion is nobody's mic yet.
export function songMics(plan, key) {
  const overview = plan?.overview;
  if (!overview || overview.source !== 'accepted') return [];
  const label = new Map((overview.mics || []).map((m) => [m.number, m.label]));
  return (overview.songs || []).map((song) => ({
    event_id: song.event_id,
    title: song.title,
    cue: song.cue,
    mics: (song.cells || [])
      .filter((c) => holds(c.name, key))
      .map((c) => micName({ number: c.number, label: label.get(c.number) })),
  }));
}

// The mic this person holds in the song that is running now, or null (no song, or not on a mic)
export function liveMic(plan, key) {
  const live = plan?.live;
  if (!live?.event_id || !live.in_plan) return null;
  const mic = (live.mics || []).find((m) => holds(m.name, key));
  return mic ? { ...mic, name: micName(mic), title: live.title } : null;
}

// What the plot and the 3D view show under a tied performer while the show runs:
// element node id -> "Anna · Mic 3". `plans` is the mic plan store's plans (list id -> plan).
export function liveMicLabels(devices, plans) {
  const out = new Map();
  for (const d of devices || []) {
    if (d.kind !== 'plot_element' || d.attributes?.element_type !== 'performer') continue;
    const link = micplanPerson(d);
    if (!link) continue;
    const mic = liveMic(plans?.[String(link.list_id)], link.key);
    if (!mic) continue;
    const who = d.attributes?.label || d.name || link.name;
    out.set(d.id, `${who} · ${mic.name}`);
  }
  return out;
}

// The mic plan lists that tied performers point at (so only those plans are loaded)
export function tiedLists(devices) {
  return [...new Set((devices || []).map(micplanPerson).filter(Boolean).map((l) => String(l.list_id)))];
}
