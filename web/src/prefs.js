export const PREFS_KEY = "gomy.prefs.v1";

export const DEFAULT_PREFS = {
  priority: "mix",
  walk: "some",
  keep_dry: true,
  mobility: false,
  step_free: false,
  train: true,
  bus: true,
  ehail: true,
  fewer_changes: false,
};

const bool = (v) => typeof v === "boolean";
const VALID = {
  priority: (v) => v === "budget" || v === "fastest" || v === "mix",
  walk: (v) => v === "little" || v === "some" || v === "lots",
  keep_dry: bool,
  mobility: bool,
  step_free: bool,
  train: bool,
  bus: bool,
  ehail: bool,
  fewer_changes: bool,
};

// Keep only the known keys, each validated; anything else falls back to the default.
export function sanitizePrefs(data) {
  if (!data || typeof data !== "object" || Array.isArray(data)) return null;
  const out = { ...DEFAULT_PREFS };
  for (const key of Object.keys(DEFAULT_PREFS)) {
    if (VALID[key](data[key])) out[key] = data[key];
  }
  return out;
}

export function loadPrefs() {
  try {
    const raw = localStorage.getItem(PREFS_KEY);
    if (raw == null) return null;
    return sanitizePrefs(JSON.parse(raw));
  } catch {
    return null;
  }
}

export function savePrefs(prefs) {
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
  } catch {
    /* storage unavailable: prefs last for this visit only */
  }
}

const LABELS = { budget: "Save money", fastest: "Get there fast", mix: "A mix" };

export function priorityLabel(p) {
  return LABELS[p] || LABELS.mix;
}
