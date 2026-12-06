export const MSG_NETWORK = "Can't reach the route server. Check that it is running.";
export const MSG_SERVER = "The route server had a problem. Try again.";
export const MSG_SEARCH = "Search did not answer. Pick the place on the map.";
export const MSG_SAME = "Start and end are the same place.";

// depart: optional "YYYY-MM-DDTHH:MM" (KL time); left out means "now".
export function planQuery(from, to, prefs, simulateRain = false, depart = null) {
  const p = new URLSearchParams({
    olat: String(from.lat),
    olon: String(from.lon),
    dlat: String(to.lat),
    dlon: String(to.lon),
    priority: prefs.priority,
    walk: prefs.walk,
    keep_dry: String(!!prefs.keep_dry),
    mobility: String(!!prefs.mobility),
    step_free: String(!!prefs.step_free),
    train: String(!!prefs.train),
    bus: String(prefs.bus !== false),
    ehail: String(!!prefs.ehail),
    fewer_changes: String(!!prefs.fewer_changes),
    simulate_rain: String(!!simulateRain),
  });
  if (depart) p.set("depart", String(depart));
  return p.toString();
}

export const MSG_REPORT_NETWORK = "No signal. Your report was not sent. Try again.";
export const MSG_VOTE_NETWORK = "No signal. Your answer was not sent. Try again.";
export const MSG_PHOTO_BIG = "That photo is too large. Choose one under 5 MB.";
export const MSG_REPORT_GONE = "This report is no longer on the map.";
export const MSG_TRIP_EXPIRED = "This shared trip has expired.";

// Pure: turn a failed response into a UI message. kind is "plan", "search",
// "report", "vote", "trip" or "reports".
export function errorMessage(kind, status, detail) {
  const text = typeof detail === "string" && detail ? detail : "";
  if (kind === "search" && status >= 500) return MSG_SEARCH;
  if (status >= 500) return MSG_SERVER;
  if (status === 413 && kind === "report") return MSG_PHOTO_BIG;
  if (status === 404 && kind === "vote") return MSG_REPORT_GONE;
  if (status === 404 && kind === "trip") return MSG_TRIP_EXPIRED;
  if ((status === 422 || status === 429) && text) return text;
  return MSG_SERVER;
}

function networkMessage(kind) {
  if (kind === "search") return MSG_SEARCH;
  if (kind === "report") return MSG_REPORT_NETWORK;
  if (kind === "vote") return MSG_VOTE_NETWORK;
  return MSG_NETWORK;
}

export const PLAN_TIMEOUT_MS = 45000;

// An abort signal that fires on the caller's signal or after `ms`. timedOut() tells which.
function withTimeout(signal, ms) {
  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    ctrl.abort();
  }, ms);
  let combined = ctrl.signal;
  let off = () => {};
  if (signal) {
    if (typeof AbortSignal !== "undefined" && typeof AbortSignal.any === "function") {
      combined = AbortSignal.any([signal, ctrl.signal]);
    } else {
      const fwd = () => ctrl.abort();
      if (signal.aborted) ctrl.abort();
      else signal.addEventListener("abort", fwd, { once: true });
      off = () => signal.removeEventListener("abort", fwd);
    }
  }
  return {
    signal: combined,
    timedOut: () => timedOut,
    done: () => {
      clearTimeout(timer);
      off();
    },
  };
}

async function request(kind, url, init = {}, timeoutMs = 0) {
  let res;
  const guard = timeoutMs > 0 ? withTimeout(init.signal, timeoutMs) : null;
  try {
    res = await fetch(url, guard ? { ...init, signal: guard.signal } : init);
  } catch (e) {
    if (guard?.timedOut()) throw new Error(MSG_SERVER);
    if (e?.name === "AbortError") throw e;
    throw new Error(networkMessage(kind));
  } finally {
    guard?.done();
  }
  if (!res.ok) {
    let detail;
    try {
      detail = (await res.json())?.detail;
    } catch {
      /* no body */
    }
    throw new Error(errorMessage(kind, res.status, detail));
  }
  try {
    return await res.json();
  } catch {
    throw new Error(kind === "search" ? MSG_SEARCH : MSG_SERVER);
  }
}

const getJson = (kind, url, signal, timeoutMs = 0) => request(kind, url, { signal }, timeoutMs);
const postJson = (kind, url, body) =>
  request(kind, url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export function searchPlaces(q, signal) {
  return getJson("search", `/api/search?q=${encodeURIComponent(q)}`, signal);
}

export function planTrip(from, to, prefs, simulateRain = false, signal, depart = null) {
  return getJson("plan", `/api/plan?${planQuery(from, to, prefs, simulateRain, depart)}`, signal, PLAN_TIMEOUT_MS);
}

// Reports. The photo is optional; FormData sets its own multipart Content-Type.
export function createReport({ type, lat, lon, note, deviceId, photo }) {
  const fd = new FormData();
  fd.append("type", type);
  fd.append("lat", String(lat));
  fd.append("lon", String(lon));
  if (note) fd.append("note", note);
  fd.append("device_id", deviceId);
  if (photo) fd.append("photo", photo);
  return request("report", "/api/reports", { method: "POST", body: fd });
}

// bounds: { minLon, minLat, maxLon, maxLat }
export function listReports(bounds, signal) {
  const bbox = [bounds.minLon, bounds.minLat, bounds.maxLon, bounds.maxLat].map((n) => n.toFixed(5)).join(",");
  return getJson("reports", `/api/reports?bbox=${bbox}`, signal);
}

export function voteReport(id, deviceId, stillThere) {
  return postJson("vote", `/api/reports/${encodeURIComponent(id)}/votes`, { device_id: deviceId, still_there: !!stillThere });
}

export function createTrip(body) {
  return postJson("trip", "/api/trips", body);
}

export function getTrip(id, signal) {
  return getJson("trip", `/api/trips/${encodeURIComponent(id)}`, signal);
}

// Trip tips and "Ask Gomy" answers. Paths are left out: the helper only needs the steps.
export const TIPS_TIMEOUT_MS = 20000;

export function slimOption(option) {
  if (!option) return null;
  const keep = ["mode", "min", "km", "start", "end", "route", "from_station", "to_station", "board_at", "wait_min", "fare_estimated"];
  return {
    name: option.name,
    minutes: option.minutes,
    cost: option.cost,
    walk_km: option.walk_km,
    open_km: option.open_km,
    arrive: option.arrive,
    legs: (option.legs ?? []).map((leg) => {
      const out = {};
      for (const k of keep) if (leg[k] !== undefined) out[k] = leg[k];
      if (leg.segments) out.segments = leg.segments.map((s) => ({ line: s.line, from: s.from, to: s.to }));
      return out;
    }),
  };
}

export function tripTips(body, signal) {
  return request(
    "tips",
    "/api/assist",
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal },
    TIPS_TIMEOUT_MS,
  );
}
