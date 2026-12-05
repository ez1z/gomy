export const DEVICE_KEY = "gomy.device.v1";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function makeId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  // Fallback for old browsers or insecure origins: RFC 4122 version 4 from getRandomValues or Math.random.
  const b = new Uint8Array(16);
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") crypto.getRandomValues(b);
  else for (let i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

let cached = null;

// Anonymous per-device id, persisted. If storage is unavailable it lasts for this visit only.
export function getDeviceId() {
  try {
    const saved = localStorage.getItem(DEVICE_KEY);
    if (saved && UUID_RE.test(saved)) return (cached = saved);
  } catch {
    if (cached) return cached;
  }
  const id = cached && UUID_RE.test(cached) ? cached : makeId();
  cached = id;
  try {
    localStorage.setItem(DEVICE_KEY, id);
  } catch {
    /* storage unavailable */
  }
  return id;
}

export function _resetDeviceCache() {
  cached = null;
}
