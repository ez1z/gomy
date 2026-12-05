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
  const i = ORDER.indexOf(from);
  if (velocity > FLICK) return ORDER[Math.max(0, i - 1)]; // dragged down fast
  if (velocity < -FLICK) return ORDER[Math.min(ORDER.length - 1, i + 1)]; // up fast
  let best = "mid";
  for (const k of ORDER) if (Math.abs(heights[k] - height) < Math.abs(heights[best] - height)) best = k;
  return best;
}

// A tap on the handle: from the middle it lowers to show the map; otherwise it goes back to the middle.
export function tapSheet(state) {
  return state === "mid" ? "peek" : "mid";
}
