// Turns the server's per-song mic table (`plan.overview`, see overview_view in
// api/app/domains/micplan/service.py) into the matrix the Mic plan Overview renders: songs as
// rows, mics as columns, one cell per (song, mic). Pure so the switch rule is unit-testable.
//
// The one mic-change rule (same as the server's `live._changes`, the report and the display):
// a cell is flagged `changed` when someone ARRIVES on a mic compared with the PREVIOUS ROW (running
// order, not "the last song the mic was used in"): a handover from another person, or a pickup of a
// mic that was idle. Shared mics ("Anna / Bo") compare as SETS of people, so Bo leaving a shared
// mic is not a change and Anna -> "Anna / Bo" is only Bo picking it up. Own/role mics (a pinned
// person's mic, the piano: `cell.own`) never count, even when different people play them.
// `from` holds who left on a true handover and is '' for a pickup from idle (the caption then says
// the person "takes the mic"). The FIRST row counts too: every non-own mic in song 1 is a pickup
// from idle (previous is empty), the same as the report's "before song" rows. A mic that goes idle
// is not a change.
// People on a mic are split on " / ", mirroring `live_tables`' join.
const people = (name) =>
  (name || '')
    .split(' / ')
    .map((p) => p.trim())
    .filter(Boolean);

export function buildMatrix(overview) {
  const mics = overview?.mics || [];
  const songs = overview?.songs || [];
  const previous = new Map(); // mic number -> name in the previous row
  let switches = 0;
  const rows = songs.map((song, index) => {
    const byNumber = new Map((song.cells || []).map((c) => [c.number, c]));
    const cells = mics.map((mic) => {
      const cell = byNumber.get(mic.number);
      const name = cell?.name || '';
      const before = previous.get(mic.number) || '';
      const beforePeople = people(before);
      const namePeople = people(name);
      const arriving = namePeople.filter((p) => !beforePeople.includes(p));
      const leaving = beforePeople.filter((p) => !namePeople.includes(p));
      const own = !!cell?.own;
      const changed = !own && arriving.length > 0;
      if (changed) switches += 1;
      previous.set(mic.number, name);
      return {
        number: mic.number,
        label: mic.label,
        name,
        playsOnly: !!cell?.plays_only,
        own,
        changed,
        from: changed ? leaving.join(' / ') : '',
      };
    });
    return {
      eventId: song.event_id,
      title: song.title,
      cue: song.cue,
      cells,
      // only the occupied cells: the phone cards list these and skip idle mics
      occupied: cells.filter((c) => c.name),
    };
  });
  return { mics, rows, switches };
}

// The same table in the shape the crew's Mic plan view takes (GET /jobs/{id}/mic-plan entries), so
// the Overview can show that exact component ("full view") next to the matrix instead of a copy.
export function toCrewShape(overview, listName = '', listId = '') {
  const mics = overview?.mics || [];
  const label = new Map(mics.map((m) => [m.number, m.label]));
  return {
    // the list's id, so the crew component can match the list's live meters (issue #342)
    list_id: listId,
    list_name: listName,
    mics,
    songs: (overview?.songs || []).map((song) => ({
      event_id: song.event_id,
      title: song.title,
      cue: song.cue,
      mics: (song.cells || []).map((c) => ({
        number: c.number,
        label: label.get(c.number) || `Mic ${c.number}`,
        name: c.name,
        plays_only: !!c.plays_only,
      })),
    })),
  };
}
