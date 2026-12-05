// Saved places kept on this device only (no account): Home, set by the user, and their campus.
import { inServiceArea } from "./geo.js";

export const SAVED_KEY = "gomy.places.v1";

export const DEFAULT_SAVED = {
  home: null,
  campus: { name: "My campus (UM)", lat: 3.1257602, lon: 101.6558796 },
};

export const SAVED_LABEL = { home: "Home", campus: "My campus (UM)" };

function place(v, label) {
  if (!v || typeof v !== "object") return undefined;
  const { lat, lon } = v;
  if (typeof lat !== "number" || typeof lon !== "number" || !inServiceArea(lat, lon)) return undefined;
  return { name: label, lat, lon };
}

// Keep only valid places; anything missing or broken falls back to the default.
export function sanitizeSaved(data) {
  const out = { ...DEFAULT_SAVED };
  if (!data || typeof data !== "object" || Array.isArray(data)) return out;
  for (const key of Object.keys(DEFAULT_SAVED)) {
    const p = place(data[key], SAVED_LABEL[key]);
    if (p) out[key] = p;
  }
  return out;
}

export function loadSaved() {
  try {
    const raw = localStorage.getItem(SAVED_KEY);
    return sanitizeSaved(raw == null ? null : JSON.parse(raw));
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

export function isSavedPlace(saved, p) {
  return Object.values(saved).some((s) => s && p && s.lat === p.lat && s.lon === p.lon);
}
