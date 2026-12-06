// Client-side rain forecast (Open-Meteo, no key) and pure helpers for the rain ribbon.
// The server also adds weather to each plan; this works even when the server's fetch fails,
// because the request comes from the traveller's own device.

import { clockLabel } from "./format.js";

const CELL = 0.05;
const TTL_MS = 15 * 60 * 1000;
const cache = new Map();

export const FORECAST_URL = "https://api.open-meteo.com/v1/forecast";

function cellOf(lat, lon) {
  return [Math.round(lat / CELL) * CELL, Math.round(lon / CELL) * CELL].map((v) => Number(v.toFixed(4)));
}

export function forecastUrl(lat, lon) {
  const [a, b] = cellOf(lat, lon);
  const q = new URLSearchParams({
    latitude: String(a),
    longitude: String(b),
    hourly: "precipitation_probability,precipitation,weather_code,apparent_temperature",
    timeformat: "unixtime",
    forecast_days: "4",
    timezone: "Asia/Kuala_Lumpur",
  });
  return `${FORECAST_URL}?${q}`;
}

const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);

// Open-Meteo hourly payload -> [{ t, prob, precip, code, feels }] sorted by t (unix seconds).
export function parseHourly(data) {
  const h = data?.hourly;
  if (!h || !Array.isArray(h.time)) return [];
  const rows = h.time
    .map((t, i) => ({
      t: num(t),
      prob: num(h.precipitation_probability?.[i]),
      precip: num(h.precipitation?.[i]),
      code: num(h.weather_code?.[i]),
      feels: num(h.apparent_temperature?.[i]),
    }))
    .filter((r) => r.t !== null);
  rows.sort((a, b) => a.t - b.t);
  return rows;
}

// Hourly rows for a place, or [] when the forecast can't be had. Cached per 0.05 degree cell.
export async function fetchHourly(lat, lon, signal) {
  const key = cellOf(lat, lon).join(",");
  const hit = cache.get(key);
  if (hit && Date.now() - hit.at < TTL_MS) return hit.rows;
  try {
    const res = await fetch(forecastUrl(lat, lon), { signal });
    if (!res.ok) return [];
    const rows = parseHourly(await res.json());
    if (rows.length) cache.set(key, { at: Date.now(), rows });
    return rows;
  } catch (e) {
    if (e?.name === "AbortError") throw e;
    return [];
  }
}

export const LEVELS = ["dry", "light", "rain", "storm"];

// One hour's rain level.
// The weather code and amount come from one model run and the chance from many, so when
// the chance is known a drizzle code or a trace of rain at a low chance is still dry.
export const RAIN_SUPPORT_PCT = 30;
// "Rain likely" only from this chance; below it a wet hour reads "showers possible".
export const RAIN_LIKELY_PCT = 60;
const rainWord = (prob) => (prob >= RAIN_LIKELY_PCT ? "Rain likely" : "Showers possible");

export function rainLevel(row) {
  if (!row) return "unknown";
  const known = typeof row.prob === "number";
  const prob = row.prob ?? 0;
  const precip = row.precip ?? 0;
  const backed = !known || prob >= RAIN_SUPPORT_PCT;
  if (row.code != null && row.code >= 95 && backed) return "storm";
  if (prob >= 60 || (backed && precip >= 0.5)) return "rain";
  if (backed && (prob >= RAIN_SUPPORT_PCT || precip >= 0.1)) return "light";
  if (precip >= 1) return "light";
  return "dry";
}

const worse = (a, b) => (LEVELS.indexOf(b) > LEVELS.indexOf(a) ? b : a);

// The row for the hour that contains `ts` (unix seconds), or null.
export function rowAt(rows, ts) {
  const hour = ts - (((ts % 3600) + 3600) % 3600);
  return rows.find((r) => r.t === hour) ?? null;
}

// Worst level and highest chance over [start, end] (unix seconds). Level "unknown" with no data.
export function windowRain(rows, start, end) {
  let level = null;
  let prob = 0;
  let peak = null;
  for (const r of rows) {
    if (r.t + 3600 <= start || r.t > end) continue;
    const l = rainLevel(r);
    if (level === null || LEVELS.indexOf(l) > LEVELS.indexOf(level)) peak = r;
    level = level === null ? l : worse(level, l);
    prob = Math.max(prob, r.prob ?? 0);
  }
  return { level: level ?? "unknown", prob, peak };
}

const isWet = (l) => l === "rain" || l === "storm";

function hourLabel(ts) {
  const d = new Date((ts + 8 * 3600) * 1000).toISOString();
  return clockLabel(d);
}

// Hour cells for the ribbon: `count` hours from the hour before departure.
// Each { t, label, prob, level, inTrip, isNow }.
export function ribbonCells(rows, depart, arrive, count = 7, now = Date.now() / 1000) {
  if (!rows.length) return [];
  const startHour = depart - (((depart % 3600) + 3600) % 3600) - 3600;
  const nowHour = now - (((now % 3600) + 3600) % 3600);
  const out = [];
  for (let i = 0; i < count; i++) {
    const t = startHour + i * 3600;
    const r = rows.find((x) => x.t === t);
    if (!r) continue;
    out.push({
      t,
      label: hourLabel(t),
      prob: r.prob ?? 0,
      level: rainLevel(r),
      inTrip: t + 3600 > depart && t <= arrive,
      isNow: t === nowHour,
    });
  }
  return out;
}

// The headline and tip for a trip: { level, title, tip, betterDepart }.
// betterDepart is a unix time to leave instead (same trip length) when that dodges the rain.
export function rainAdvice(rows, depart, arrive, now = Date.now() / 1000) {
  if (!rows.length) return null;
  const trip = windowRain(rows, depart, arrive);
  const length = Math.max(arrive - depart, 600);
  const at = !trip.peak ? "" : trip.peak.t <= depart && depart < trip.peak.t + 3600 ? "as you leave" : `around ${hourLabel(trip.peak.t)}`;
  if (!isWet(trip.level)) {
    const later = windowRain(rows, arrive, arrive + 2 * 3600);
    if (trip.level === "light") {
      return { level: "light", title: trip.prob >= RAIN_SUPPORT_PCT ? `Showers possible (${trip.prob}%)` : "A light shower is possible", tip: "Take an umbrella. Routes with covered walkways keep you drier.", betterDepart: null };
    }
    if (isWet(later.level) && later.peak) {
      return { level: "dry", title: "Dry for your trip", tip: `${rainWord(later.prob)} from ${hourLabel(later.peak.t)}. You'll arrive before it starts.`, betterDepart: null };
    }
    return { level: "dry", title: "Dry for your trip", tip: "No rain expected while you travel.", betterDepart: null };
  }
  // Wet trip: look for a dry slot to leave in, earlier first (not before now), then later, within 3 hours.
  const candidates = [];
  for (let k = 1; k <= 6; k++) candidates.push(depart - k * 1800, depart + k * 1800);
  const ok = candidates
    .filter((t) => t >= now - 60 && Math.abs(t - depart) <= 3 * 3600)
    .filter((t) => !isWet(windowRain(rows, t, t + length).level) && windowRain(rows, t, t + length).level !== "unknown")
    .sort((a, b) => Math.abs(a - depart) - Math.abs(b - depart));
  const better = ok[0] ?? null;
  const word = trip.level === "storm" ? "Thunderstorm likely" : rainWord(trip.prob);
  const tip = better
    ? `${better < depart ? "Leave" : "Wait and leave"} at ${hourLabel(better)} ${better < depart ? "to beat it" : "to miss it"}, or pick a route with less open walking.`
    : "Pick a route with covered walkways or a Grab/Bolt leg to stay dry.";
  return { level: trip.level, title: `${word} ${at} (${trip.prob}%)`, tip, betterDepart: better };
}

// Minutes of wet overlap for a time interval [s, e).
function wetMinutes(rows, s, e) {
  let mins = 0;
  for (const r of rows) {
    const h = r.t, hEnd = r.t + 3600;
    if (hEnd <= s || h >= e) continue;
    if (!isWet(rainLevel(r))) continue;
    mins += (Math.min(e, hEnd) - Math.max(s, h)) / 60;
  }
  return mins;
}

// Minutes of open-air walking in wet hours for one option, from its legs' start/end times.
export function wetWalkMinutes(option, rows) {
  let mins = 0;
  for (const leg of option?.legs ?? []) {
    if (leg.mode !== "walk" || !leg.start) continue;
    const s = Date.parse(leg.start) / 1000;
    const e = leg.end ? Date.parse(leg.end) / 1000 : s + (leg.min || 0) * 60;
    if (!Number.isFinite(s) || !Number.isFinite(e) || e <= s) continue;
    mins += wetMinutes(rows, s, e) * (1 - (leg.covered_share || 0));
  }
  return Math.round(mins);
}

// A short line for a time chip: "Rain 70%", "Dry", or "" when unknown.
export function chipRain(rows, ts) {
  const r = rowAt(rows, ts);
  if (!r) return { level: "unknown", text: "" };
  const level = rainLevel(r);
  if (level === "dry") return { level, text: "Dry" };
  if (level === "storm") return { level, text: `Storm ${r.prob ?? ""}%`.trim() };
  if (level === "light") return { level, text: (r.prob ?? 0) >= RAIN_SUPPORT_PCT ? `Showers ${r.prob}%` : "Light shower" };
  return { level, text: `Rain ${r.prob ?? 0}%` };
}
