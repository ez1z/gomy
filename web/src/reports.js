// Pure helpers for reports and shared trips.
import { DEFAULT_PREFS, sanitizePrefs } from "./prefs.js";

// symbol is the visible letter on the map marker (colour alone never carries the type).
export const REPORT_TYPES = [
  { value: "blocked", label: "Blocked path", symbol: "B" },
  { value: "no_sidewalk", label: "No sidewalk", symbol: "W" },
  { value: "no_shelter", label: "No shelter", symbol: "S" },
  { value: "unsafe", label: "Feels unsafe", symbol: "!" },
  { value: "flooded", label: "Flooded / pools water", symbol: "F", hint: "After rain", tone: "water" },
  { value: "narrow_path", label: "Narrow path", symbol: "N" },
  { value: "uneven_surface", label: "Uneven surface", symbol: "U" },
  { value: "no_ramp", label: "Steps / no ramp", symbol: "R" },
];

export const NOTE_MAX = 200;
export const PHOTO_MAX_BYTES = 5 * 1024 * 1024;

export function reportType(value) {
  return REPORT_TYPES.find((t) => t.value === value) ?? { value, label: "Problem", symbol: "?" };
}

export function reportAria(report) {
  return `Report: ${reportType(report?.type).label}`;
}

export function problemCount(option) {
  const n = option?.reports?.length ?? 0;
  if (!n) return "";
  return `${n} reported problem${n === 1 ? "" : "s"} on this route`;
}

// "just now", "5 minutes ago", "1 hour ago", "3 days ago". Timestamps arrive as ISO UTC with "Z".
export function relativeTime(iso, now = Date.now()) {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "";
  const sec = Math.max(0, Math.round((now - t) / 1000));
  if (sec < 60) return "just now";
  const unit = (n, w) => `${n} ${w}${n === 1 ? "" : "s"} ago`;
  const min = Math.floor(sec / 60);
  if (min < 60) return unit(min, "minute");
  const hr = Math.floor(min / 60);
  if (hr < 24) return unit(hr, "hour");
  return unit(Math.floor(hr / 24), "day");
}

export function bboxOf(bounds) {
  return { minLon: bounds.getWest(), minLat: bounds.getSouth(), maxLon: bounds.getEast(), maxLat: bounds.getNorth() };
}

// Share links
export function shareUrl(origin, id) {
  return `${origin}/?trip=${encodeURIComponent(id)}`;
}

export function tripIdFromSearch(search) {
  const id = new URLSearchParams(search ?? "").get("trip");
  return id && id.trim() ? id.trim() : null;
}

// Only the six known preference keys are sent (the backend rejects extras).
export function pickPrefs(prefs) {
  return sanitizePrefs(prefs ?? DEFAULT_PREFS) ?? { ...DEFAULT_PREFS };
}

export function buildTripBody(from, to, prefs, optionName) {
  return {
    olat: from.lat,
    olon: from.lon,
    dlat: to.lat,
    dlon: to.lon,
    origin_label: String(from.name ?? "").slice(0, 120),
    destination_label: String(to.name ?? "").slice(0, 120),
    preferences: pickPrefs(prefs),
    option_name: String(optionName ?? "").slice(0, 120),
  };
}

// Turn a stored trip back into app state.
export function tripState(trip) {
  return {
    from: { name: trip.origin_label || "Start", lat: trip.olat, lon: trip.olon },
    to: { name: trip.destination_label || "End", lat: trip.dlat, lon: trip.dlon },
    prefs: pickPrefs(trip.preferences),
    optionName: trip.option_name || null,
  };
}
