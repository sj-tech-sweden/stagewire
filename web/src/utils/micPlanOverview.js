// Turns the server's per-song mic table (`plan.overview`, see overview_view in
// api/app/domains/micplan/service.py) into the matrix the Mic plan Overview renders: songs as
// rows, mics as columns, one cell per (song, mic). Pure so the switch rule is unit-testable.
//
// A cell is flagged `changed` when the mic carries a different person than in the PREVIOUS ROW
// (running order, not "the last song the mic was used in"): that is the moment the crew has to
// hand the mic over. `from` holds the previous person on a true swap and is '' when the mic was
// idle in the previous song (the person just takes it). The first row never counts as a change,
// and a mic that goes idle is not a change either (nobody takes it).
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
      const changed = index > 0 && !!name && name !== before;
      if (changed) switches += 1;
      previous.set(mic.number, name);
      return {
        number: mic.number,
        label: mic.label,
        name,
        playsOnly: !!cell?.plays_only,
        changed,
        from: changed ? before : '',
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
export function toCrewShape(overview, listName = '') {
  const mics = overview?.mics || [];
  const label = new Map(mics.map((m) => [m.number, m.label]));
  return {
    list_id: '',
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
