const EARTH_RADIUS_M = 6371000;

export const PILL_TEXT = {
  waiting: "Waiting for location",
  following: "Following your location",
  blocked: "Location is blocked",
  failed: "Can't find your location",
  unavailable: "This browser can't share your location.",
};
const ERROR_STATUSES = new Set(["blocked", "failed", "unavailable"]);

// Text for the one polite status node: the location error while there is one, otherwise the
// current step. Distance is left out on purpose so GPS updates are not read aloud.
export function announcement(status, action, meta) {
  if (ERROR_STATUSES.has(status)) return PILL_TEXT[status];
  return [action, meta].filter(Boolean).join(". ");
}
const toRad = (deg) => (deg * Math.PI) / 180;

// Great-circle distance in metres between two [lat, lon] points (haversine).
export function distanceM(a, b) {
  const dLat = toRad(b[0] - a[0]);
  const dLon = toRad(b[1] - a[1]);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a[0])) * Math.cos(toRad(b[0])) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_M * Math.asin(Math.min(1, Math.sqrt(h)));
}

// One [lat, lon] target per row. A row without an end point takes the next row's end,
// and the last row falls back to the destination.
export function endPoints(rows, to) {
  const ends = new Array(rows.length);
  let next = [to.lat, to.lon];
  for (let k = rows.length - 1; k >= 0; k--) {
    const own = rows[k].end;
    ends[k] = own ?? next;
    next = ends[k];
  }
  return ends;
}

// Moves past every row whose end point is within radiusM of pos, so one fix can skip
// several rows. Never goes back, and stops at ends.length (the arrival index).
export function advanceStep(index, ends, pos, radiusM = 40) {
  let i = Math.min(index, ends.length);
  if (!pos) return i;
  while (i < ends.length && distanceM(pos, ends[i]) <= radiusM) i++;
  return i;
}

// Minutes still to go from row index onward, rounded to a whole number.
export function remainingMin(rows, index) {
  let sum = 0;
  for (let k = Math.max(0, index); k < rows.length; k++) sum += rows[k].min || 0;
  return Math.round(sum);
}
