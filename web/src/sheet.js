// Bottom sheet on phones: three resting heights the panel snaps to after a drag or a tap.
export const PEEK_PX = 76;
export const FULL_GAP_PX = 84; // map strip kept above a full sheet, for the trip pill
const FLICK = 0.45; // px per ms; a faster release moves one step in that direction

export const ORDER = ["peek", "mid", "full"];

export function sheetHeights(viewportH, midPx) {
  const full = Math.max(PEEK_PX + 40, viewportH - FULL_GAP_PX);
  const mid = Math.min(Math.max(midPx || viewportH * 0.6, PEEK_PX + 20), full - 20);
  return { peek: PEEK_PX, mid, full };
}

// Where a released drag settles: a flick moves one step from where it started,
// otherwise the nearest resting height wins.
export function snapSheet(height, heights, velocity = 0, from = "mid") {
  // A flick goes to the next resting height past where the sheet was let go, in the
  // direction of the flick, and never back past where the drag began.
  if (Math.abs(velocity) > FLICK) {
    const up = velocity < 0;
    const start = ORDER.indexOf(from);
    const ahead = ORDER.filter((k, i) => (up ? i > start && heights[k] >= height - 1 : i < start && heights[k] <= height + 1));
    if (ahead.length) return up ? ahead[0] : ahead[ahead.length - 1];
    const passed = ORDER.filter((k, i) => (up ? i > start : i < start));
    if (passed.length) return up ? passed[passed.length - 1] : passed[0];
    return from;
  }
  let best = "mid";
  for (const k of ORDER) if (Math.abs(heights[k] - height) < Math.abs(heights[best] - height)) best = k;
  return best;
}

export function tapSheet(state) {
  return state === "mid" ? "peek" : "mid";
}
