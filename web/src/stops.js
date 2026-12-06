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
