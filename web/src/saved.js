// Saved places kept on this device only (no account): Home and Campus, both set by the
// user. Nothing is shared between people, so nobody gets someone else's campus.
import { inServiceArea } from "./geo.js";

export const SAVED_KEY = "gomy.places.v2";
const OLD_KEY = "gomy.places.v1";
// v1 filled in UM for everyone; that campus was never the user's own choice
const OLD_DEFAULT_CAMPUS = { lat: 3.1257602, lon: 101.6558796 };

export const SAVED_KINDS = ["home", "campus"];
export const DEFAULT_SAVED = { home: null, campus: null };
export const SAVED_LABEL = { home: "Home", campus: "Campus" };

function place(v, label) {
  if (!v || typeof v !== "object") return undefined;
  const { lat, lon } = v;
  if (typeof lat !== "number" || typeof lon !== "number" || !inServiceArea(lat, lon)) return undefined;
  return { name: label, lat, lon };
}

// Keep only valid places; anything missing or broken is left unset.
export function sanitizeSaved(data) {
  const out = { ...DEFAULT_SAVED };
  if (!data || typeof data !== "object" || Array.isArray(data)) return out;
  for (const key of SAVED_KINDS) {
    const p = place(data[key], SAVED_LABEL[key]);
    if (p) out[key] = p;
  }
  return out;
}

function fromOld(raw) {
  const old = sanitizeSaved(JSON.parse(raw));
  const c = old.campus;
  if (c && c.lat === OLD_DEFAULT_CAMPUS.lat && c.lon === OLD_DEFAULT_CAMPUS.lon) old.campus = null;
  return old;
}

export function loadSaved() {
  try {
    const raw = localStorage.getItem(SAVED_KEY);
    if (raw != null) return sanitizeSaved(JSON.parse(raw));
    const old = localStorage.getItem(OLD_KEY);
    return old == null ? { ...DEFAULT_SAVED } : fromOld(old);
  } catch {
    return { ...DEFAULT_SAVED };
  }
}

export function saveSaved(saved) {
  try {
    localStorage.setItem(SAVED_KEY, JSON.stringify(saved));
  } catch {
    /* storage unavailable: saved places last for this visit only */
  }
}

// Store a place under a key and return the new set.
export function setSaved(key, p) {
  const next = { ...loadSaved(), [key]: place(p, SAVED_LABEL[key]) ?? null };
  saveSaved(next);
  return next;
}

export function samePlace(a, b) {
  return !!a && !!b && a.lat === b.lat && a.lon === b.lon;
}

export function isSavedPlace(saved, p) {
  return Object.values(saved).some((s) => samePlace(s, p));
}
