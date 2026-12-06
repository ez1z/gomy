import { distanceM } from "./journey.js";
import { klLocalIso } from "./format.js";

export const MAX_STOPS = 3;
export const STAY_CHOICES = [
  { min: 15, label: "15 min" },
  { min: 30, label: "30 min" },
  { min: 60, label: "1 hour" },
  { min: 120, label: "2 hours" },
];
export const DEFAULT_STAY_MIN = 30;

const at = (p) => [p.lat, p.lon];

// Distance along the stops in this order, from start to end.
export function chainM(from, stops, to) {
  const pts = [from, ...stops.map((s) => s.place), to];
  let m = 0;
  for (let i = 1; i < pts.length; i++) m += distanceM(at(pts[i - 1]), at(pts[i]));
  return m;
}

function permutations(list) {
  if (list.length <= 1) return [list];
  return list.flatMap((x, i) => permutations([...list.slice(0, i), ...list.slice(i + 1)]).map((p) => [x, ...p]));
}

// The order with the least travel between stops: less riding, less walking, less time.
// Ties keep the order the stops were added in.
export function bestOrder(from, stops, to) {
  if (!from || !to || stops.length < 2) return stops;
  let best = stops;
  let bestM = chainM(from, stops, to);
  for (const p of permutations(stops)) {
    const m = chainM(from, p, to);
    if (m < bestM - 1) {
      best = p;
      bestM = m;
    }
  }
  return best;
}

export function moveStop(stops, i, dir) {
  const j = i + dir;
  if (j < 0 || j >= stops.length) return stops;
  const out = [...stops];
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}

// Leave a stop after the stay: arrival (an ISO time with offset) plus the stay, as a
// Kuala Lumpur local "YYYY-MM-DDTHH:MM" for the planner.
export function departAfter(arriveIso, stayMin) {
  const t = Date.parse(arriveIso ?? "");
  if (Number.isNaN(t)) return null;
  return klLocalIso(new Date(t + stayMin * 60000));
}

export function stayLabel(min) {
  return STAY_CHOICES.find((c) => c.min === min)?.label ?? `${min} min`;
}

// Rough minutes for one part of a trip before its routes come back: about 20 km/h door to
// door on the straight-line distance, plus 10 minutes to get going.
export function guessLegMin(a, b) {
  return Math.round(10 + (distanceM(at(a), at(b)) / 1000) * 3);
}

// Whole trip length in minutes, start to end: each part's known length (or a guess while its
// routes load) plus the stay at every stop. legMin[k] is null for a part not planned yet.
export function tripMinutes(points, stays, legMin = []) {
  if (points.length < 2) return null;
  let min = 0;
  for (let k = 0; k < points.length - 1; k++) {
    const known = legMin[k];
    min += Number.isFinite(known) && known > 0 ? known : guessLegMin(points[k], points[k + 1]);
    if (k < points.length - 2) min += stays[k] ?? 0;
  }
  return min;
}
