// Instant place suggestions without a network call: landmarks first, then rail stations.
import { STATIONS } from "./stations.js";
import { stationName } from "./format.js";

export const LANDMARKS = [
  { name: "APU", detail: "Asia Pacific University, Bukit Jalil", lat: 3.0557071, lon: 101.7009925, aliases: ["asia pacific university", "apiit"] },
  { name: "KLCC", detail: "Petronas Twin Towers", lat: 3.1573751, lon: 101.7123797, aliases: ["petronas", "twin towers", "suria klcc"] },
  { name: "KL Sentral", detail: "Main rail hub", lat: 3.1341106, lon: 101.6865153, aliases: ["sentral", "kl sentral station"] },
  { name: "Bukit Bintang", detail: "Pavilion, shopping street", lat: 3.149154, lon: 101.7129531, aliases: ["pavilion", "bintang"] },
  { name: "Universiti Malaya", detail: "UM main campus", lat: 3.1257602, lon: 101.6558796, aliases: ["um", "university of malaya"] },
];

const STATION_PLACES = STATIONS.map((s) => ({ name: stationName(s.name), detail: s.detail, lat: s.lat, lon: s.lon }));

const norm = (s) => String(s ?? "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

// Rank: name starts with query (0), a word starts with it (1), contains it (2), alias match (3).
function rank(place, q) {
  const n = norm(place.name);
  if (n.startsWith(q)) return 0;
  if (n.split(" ").some((w) => w.startsWith(q))) return 1;
  if (n.includes(q)) return 2;
  if ((place.aliases ?? []).some((a) => norm(a).includes(q))) return 3;
  if (norm(place.detail).includes(q)) return 4;
  return -1;
}

// Up to `max` local matches for the typed text. Fewer than 2 characters gives none.
export function suggestPlaces(text, max = 6) {
  const q = norm(text);
  if (q.length < 2) return [];
  const scored = [];
  [...LANDMARKS, ...STATION_PLACES].forEach((p, i) => {
    const r = rank(p, q);
    if (r >= 0) scored.push({ p, r, i });
  });
  scored.sort((a, b) => a.r - b.r || a.i - b.i);
  const out = [];
  const seen = new Set();
  for (const { p } of scored) {
    const key = norm(p.name);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ name: p.name, detail: p.detail, lat: p.lat, lon: p.lon });
    if (out.length >= max) break;
  }
  return out;
}
