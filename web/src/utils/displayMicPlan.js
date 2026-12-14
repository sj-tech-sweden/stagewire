// Which songs the /display mic plan card lists.
//
// Inputs: the full running order, the index of the running song (-1 when nothing runs), the card's
// `scope` ('all' | 'current_next'), its `follow` flag and its optional `max_songs`.
//
// Rules (kept in one pure function so they are unit-tested and the card and editor agree):
//  - The window starts at the running song, or at the first song while nothing runs.
//  - scope 'current_next' is a window of two songs from that start. It always applies.
//  - max_songs only applies with follow ON: follow mode is the only one with a bounded card, so a
//    limit there is about fitting the screen. With follow OFF the card is full height and lists
//    everything the scope allows, so the setting is ignored (the editor says so).
//  - With follow ON and a max_songs, the window is cut to that many songs counted from the start;
//    songs before the running one are not shown. When both limits apply the smaller wins.
//  - With follow ON, scope 'all' and no max_songs, the whole list is returned (the card scrolls and
//    the running song is placed at the top), so earlier songs stay reachable above it.
export function micPlanWindow(events, runningIndex, { scope = 'all', follow = false, maxSongs = null } = {}) {
  const start = runningIndex >= 0 ? runningIndex : 0;
  let count = Infinity;
  if (scope === 'current_next') count = 2;
  if (follow && Number.isInteger(maxSongs) && maxSongs >= 1) count = Math.min(count, maxSongs);
  // A bounded window starts at the running song; an unbounded one is the whole list.
  if (count === Infinity) return events;
  return events.slice(start, start + count);
}
