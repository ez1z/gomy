// Pure display helpers for the results screen.

export const STRIP_BLUE = "#1D4ED8";
export const STRIP_INK = "#13213C";
export const STRIP_TEAL = "#0B6E61";

const KEEP_UPPER = new Set(["KL", "KLCC", "LRT", "MRT", "BRT", "KTM", "UM", "TRX", "PPR", "IOI", "KPJ", "USJ", "SS", "PJ", "PWTC", "UITM", "UPM", "UOB", "CBP", "SA", "SK", "SMK", "SJK", "SJKC", "SJKT", "AEON", "PPUM", "HKL", "UKM", "LRT3"]);

// "PASAR SENI" -> "Pasar Seni", "KUALA-LUMPUR" -> "Kuala-Lumpur". Known acronyms and any token with a digit stay uppercase.
export function stationName(s) {
  if (!s) return "";
  return String(s)
    .trim()
    .replace(/\s+/g, " ")
    .replace(/[^\s-]+/g, (t) => {
      const up = t.toUpperCase();
      if (KEEP_UPPER.has(up) || /\d/.test(t)) return up;
      return t.charAt(0).toUpperCase() + t.slice(1).toLowerCase();
    });
}

// Weather line. Prefers the server's trip summary; never claims "No rain" unless the server said it knows.
export function rainText(weather) {
  const summary = typeof weather?.summary === "string" ? weather.summary.trim() : "";
  if (summary) return summary;
  if (weather?.simulated) return "Simulated rain";
  if (!weather || weather.known === false) return "Weather unavailable";
  if (weather.raining) return "Raining at your start now";
  return "No rain at your start now";
}

// Rain styling applies to real rain, the simulated demo rain and any trip weather watch or warning.
export function isRainy(weather) {
  return !!(weather?.raining || weather?.simulated || weather?.level === "watch" || weather?.level === "warning");
}

// Trip weather and departure time. All times are Kuala Lumpur time.

export const KL_TZ = "Asia/Kuala_Lumpur";
export const DEPART_MAX_HOURS = 72;
export const MSG_DEPART_PAST = "That time has passed. Pick a later time.";
export const MSG_DEPART_FAR = "Pick a time within the next 3 days.";

// "2026-12-05T17:40:00+08:00" -> "5:40pm"; "...T18:00..." -> "6pm". Reads hh:mm straight
// from the string (the server already sends KL time), so the device zone does not matter.
export function clockLabel(iso) {
  const m = /T(\d{2}):(\d{2})/.exec(String(iso ?? ""));
  if (!m) return "";
  const h = Number(m[1]);
  const min = m[2];
  if (h > 23 || Number(min) > 59) return "";
  const suffix = h < 12 ? "am" : "pm";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return min === "00" ? `${h12}${suffix}` : `${h12}:${min}${suffix}`;
}

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

// "YYYY-MM-DD" from an ISO string, or "".
function isoDate(iso) {
  const m = /^(\d{4}-\d{2}-\d{2})T/.exec(String(iso ?? ""));
  return m ? m[1] : "";
}

// Clock time, with a short weekday ("Sat 5:30pm") when the date is not `today` ("YYYY-MM-DD").
function dayClock(iso, today) {
  const clock = clockLabel(iso);
  if (!clock) return "";
  const d = isoDate(iso);
  if (!today || !d || d === today) return clock;
  const [y, mo, da] = d.split("-").map(Number);
  return `${DAYS[new Date(Date.UTC(y, mo - 1, da)).getUTCDay()]} ${clock}`;
}

// "Leave 5:30pm · Arrive 6:05pm". Either half is left out when its time is missing.
// With `today` ("YYYY-MM-DD", KL), a time on another day gets its weekday.
export function departLabel(depart, arrive, today = "") {
  const leave = dayClock(depart, today);
  const reach = dayClock(arrive, today);
  return [leave && `Leave ${leave}`, reach && `Arrive ${reach}`].filter(Boolean).join(" \u00b7 ");
}

const HAZARD_LABELS = {
  rain: "Rain",
  downpour: "Heavy rain",
  storm: "Storm",
  heat: "Hot",
  uv: "High UV",
  haze: "Haze",
  wind: "Windy",
};

export function hazardLabel(kind) {
  return HAZARD_LABELS[kind] ?? "Weather";
}

// Hazards that have something to show; tolerates a missing or malformed list.
export function hazardList(list) {
  return (Array.isArray(list) ? list : []).filter((h) => h && typeof h === "object" && h.kind);
}

// Up to `max` badges for an option card: warnings before watches, otherwise the
// server's order, one badge per label. Each is { kind, label, level }.
export function hazardBadges(option, max = 2) {
  const list = hazardList(option?.hazards);
  const sorted = [...list.filter((h) => h.level === "warning"), ...list.filter((h) => h.level !== "warning")];
  const out = [];
  const seen = new Set();
  for (const h of sorted) {
    const label = hazardLabel(h.kind);
    if (seen.has(label)) continue;
    seen.add(label);
    out.push({ kind: h.kind, label, level: h.level === "warning" ? "warning" : "watch" });
    if (out.length >= max) break;
  }
  return out;
}

const klFormat = new Intl.DateTimeFormat("en-CA", {
  timeZone: KL_TZ,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

// A Date as "YYYY-MM-DDTHH:MM" in KL time (the datetime-local format), whatever the device zone.
export function klLocalIso(date) {
  const parts = {};
  for (const p of klFormat.formatToParts(date)) parts[p.type] = p.value;
  const hour = parts.hour === "24" ? "00" : parts.hour;
  return `${parts.year}-${parts.month}-${parts.day}T${hour}:${parts.minute}`;
}

// The departure chips. `minutes` is the offset from now for the relative chips.
export const DEPART_CHOICES = [
  { id: "now", label: "Now" },
  { id: "in30", label: "In 30 min", minutes: 30 },
  { id: "in60", label: "In 1 hour", minutes: 60 },
  { id: "pick", label: "Pick a time" },
];

// The chips with what each would send right now: `depart` is a KL "YYYY-MM-DDTHH:MM"
// string, or null for "Now" (and for "Pick a time", whose value comes from the input).
export function departOptions(nowDate) {
  return DEPART_CHOICES.map((c) => ({
    ...c,
    depart: c.minutes ? klLocalIso(new Date(nowDate.getTime() + c.minutes * 60000)) : null,
  }));
}

// Limits for the "Pick a time" input: now .. now + 72 h, KL time.
export function departBounds(nowDate) {
  return {
    min: klLocalIso(nowDate),
    max: klLocalIso(new Date(nowDate.getTime() + DEPART_MAX_HOURS * 3600000)),
  };
}

// The `depart` to send for a chip choice, or null for "now". An empty pick means now.
export function resolveDepart(choice, picked, nowDate) {
  if (choice === "pick") return picked ? picked : null;
  const c = departOptions(nowDate).find((o) => o.id === choice);
  return c?.depart ?? null;
}

// A key that changes only when the departure the user asked for changes. Relative chips
// stay one key, so their time is worked out afresh each time a plan starts.
export function departKey(choice, picked) {
  if (choice === "pick") return picked ? `at:${picked}` : "now";
  return DEPART_CHOICES.some((c) => c.id === choice) ? choice : "now";
}

// Message for a picked time outside the range the server takes (from 10 minutes ago to
// now + 72 h), else "". Same words as the server.
export function departError(picked, nowDate) {
  if (!picked) return "";
  const { max } = departBounds(nowDate);
  if (picked < klLocalIso(new Date(nowDate.getTime() - 10 * 60000))) return MSG_DEPART_PAST;
  if (picked > max) return MSG_DEPART_FAR;
  return "";
}

function rm(n) {
  return Number.isInteger(n) ? `RM${n}` : `RM${n.toFixed(2)}`;
}

// Price rules: [0,0] is "Free"; lo == hi shows one value (2 dp only when it is
// fractional, e.g. a rail fare of 1.7 -> "about RM1.70"). A real range is
// estimated, so each end is rounded to whole RM ([13.9, 21.9] -> "about RM14-22").
// If rounding makes both ends equal, show a single value.
export function price(cost) {
  if (!Array.isArray(cost) || cost.length < 2) return "";
  const [lo, hi] = cost;
  if (lo === 0 && hi === 0) return "Free";
  if (lo === hi) return `about ${rm(lo)}`;
  const a = Math.round(lo);
  const b = Math.round(hi);
  if (a === b) return `about RM${a}`;
  return `about RM${a}\u2013${b}`;
}

export function distance(km) {
  const m = Math.round((km * 1000) / 10) * 10;
  if (m < 1000) return `${m} m`;
  return `${km.toFixed(1)} km`;
}

// Rail lines are usually named without "Line"; add it for speech like "Take the Kelana Jaya Line".
// "Bus T789" for a bus route number.
export function busLine(route) {
  const r = String(route ?? "").trim();
  return r ? `Bus ${r}` : "Bus";
}

export function lineName(line) {
  const l = String(line ?? "").trim();
  if (!l) return "train";
  if (/^bus\b/i.test(l)) return l;
  if (/\b(line|monorail|brt)$/i.test(l)) return l;
  return `${l} Line`;
}

function pathLength(path) {
  let d = 0;
  for (let i = 1; i < (path?.length ?? 0); i++) {
    d += Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]);
  }
  return d;
}

// Journey strip pieces: share = leg minutes / total minutes. A train leg is split
// into its line segments by path length so a change of line shows as a change of colour.
export function stripParts(option) {
  const legs = option?.legs ?? [];
  if (!legs.length) return [];
  const total = legs.reduce((s, l) => s + (l.min || 0), 0);
  const share = (min) => (total > 0 ? (min || 0) / total : 1 / legs.length);
  const parts = [];
  for (const leg of legs) {
    const sh = share(leg.min);
    if (leg.mode === "bus") {
      const s = leg.segments?.[0] ?? {};
      parts.push({ mode: "bus", share: sh, color: hexColor(s.color), line: busLine(s.line ?? leg.route), min: leg.min || 0 });
    } else if (leg.mode === "train") {
      const segs = leg.segments?.length ? leg.segments : [{ line: "Train", color: STRIP_INK, path: [] }];
      const lens = segs.map((s) => pathLength(s.path));
      const sum = lens.reduce((a, b) => a + b, 0);
      segs.forEach((s, i) => {
        const f = sum > 0 ? lens[i] / sum : 1 / segs.length;
        parts.push({ mode: "train", share: sh * f, color: hexColor(s.color), line: s.line, min: (leg.min || 0) * f });
      });
    } else if (leg.mode === "ehail") {
      parts.push({ mode: "ehail", share: sh, color: STRIP_INK, min: leg.min || 0 });
    } else {
      // Split the walk into its covered and open-air stretches, covered first.
      const cs = Math.min(1, Math.max(0, Number(leg.covered_share) || 0));
      const min = leg.min || 0;
      if (cs > 0) parts.push({ mode: "walk", covered: true, share: sh * cs, color: STRIP_TEAL, min: min * cs });
      if (cs < 1) parts.push({ mode: "walk", share: sh * (1 - cs), color: STRIP_BLUE, min: min * (1 - cs) });
    }
  }
  return parts;
}

// Walking minutes under cover and in the open for one option. recorded is false when no
// walk leg carries cover data, so the card can say "no cover recorded" instead of 0.
export function walkCoverSplit(option) {
  let covered = 0;
  let open = 0;
  let recorded = false;
  for (const leg of option?.legs ?? []) {
    if (leg.mode !== "walk") continue;
    const min = leg.min || 0;
    if (typeof leg.covered_share === "number") recorded = true;
    const cs = Math.min(1, Math.max(0, Number(leg.covered_share) || 0));
    covered += min * cs;
    open += min * (1 - cs);
  }
  covered = Math.round(covered);
  open = Math.round(open);
  return { covered, open, recorded };
}

// "4 min under cover · 8 min open-air", or "" when there is no walking.
export function coverSplitText(option) {
  const { covered, open, recorded } = walkCoverSplit(option);
  if (covered + open === 0) return "";
  if (!recorded) return `${open} min walking · no cover recorded`;
  if (covered === 0) return `${open} min open-air walking`;
  if (open === 0) return `${covered} min walking, all under cover`;
  return `${covered} min under cover \u00b7 ${open} min open-air`;
}

// Line colours arrive as hex, sometimes without the leading "#".
export function hexColor(c) {
  if (!c) return STRIP_INK;
  return String(c).startsWith("#") ? c : `#${c}`;
}

export const PUTRAJAYA_YELLOW = "#FFCD00";
export function isPutrajaya(color, line) {
  return hexColor(color).toUpperCase() === PUTRAJAYA_YELLOW || /putrajaya/i.test(line ?? "");
}

export const MSG_NO_ROUTE = "No route found with these choices. Allow Grab/Bolt or more walking.";

// The frontend's own "no route" text, or "" when the server notices already say it.
export function noRouteFallback(notices) {
  return (notices ?? []).includes(MSG_NO_ROUTE) ? "" : MSG_NO_ROUTE;
}

// Where a walk leg goes: the next train's first station, "your destination" for the
// last leg, otherwise the pickup point before a Grab/Bolt leg.
export function walkTarget(legs, i) {
  const next = legs?.[i + 1];
  if (!next) return "your destination";
  if (next.mode === "train" || next.mode === "bus") {
    const st = next.from_station ?? next.segments?.[0]?.from;
    return st ? stationName(st) : next.mode === "bus" ? "the bus stop" : "the station";
  }
  if (next.mode === "ehail") return "the pickup point";
  return "your destination";
}

// "Walk 400 m to Pasar Seni (5 min)"
export function walkStepText(legs, i) {
  const l = legs[i];
  return `Walk ${distance(l.km)} to ${walkTarget(legs, i)} (${Math.round(l.min)} min)`;
}

// One item per leg in order; a train leg gives one item per line segment.
export function modeSummary(option) {
  const items = [];
  for (const leg of option?.legs ?? []) {
    if (leg.mode === "bus") {
      items.push({ kind: "bus", label: busLine(leg.segments?.[0]?.line ?? leg.route), color: hexColor(leg.segments?.[0]?.color) });
    } else if (leg.mode === "train") {
      if (!leg.segments?.length) items.push({ kind: "train", label: "Train", color: STRIP_INK });
      for (const s of leg.segments ?? []) items.push({ kind: "train", label: lineName(s.line), color: hexColor(s.color) });
    } else if (leg.mode === "ehail") {
      items.push({ kind: "ehail", label: "Grab/Bolt" });
    } else {
      items.push({ kind: "walk", label: "Walk" });
    }
  }
  return items;
}

// Text under the journey strip: blank for slivers, minutes with a unit for a one-part strip.
export function stripLabel(part, count) {
  if (part.share < 0.12) return "";
  const m = Math.round(part.min);
  return count === 1 ? `${m} min` : `${m}`;
}

function lastPoint(path) {
  return path?.length ? path[path.length - 1] : null;
}

function joinMeta(...parts) {
  return parts.filter(Boolean).join(" \u00b7 ");
}

// Rows for the expanded "Steps" list of the selected option. A leg's weather hazards go on
// its last row (`hazards`, possibly empty).
export function stepRows(option) {
  const legs = option?.legs ?? [];
  const rows = [];
  legs.forEach((leg, i) => {
    const min = leg.min || 0;
    if (leg.mode === "bus") {
      const s = leg.segments?.[0] ?? {};
      const line = busLine(s.line ?? leg.route);
      const fare = leg.rm ? `${price(leg.rm)} fare${leg.fare_estimated ? " (estimate)" : ""}` : "";
      const board = clockLabel(leg.board_at);
      rows.push({
        kind: "bus",
        action: `Take ${line} to ${stationName(s.to ?? leg.to_station)}`,
        meta: joinMeta(board && `Next bus ${board}`, `${Math.round(leg.ride_min ?? min)} min ride`,
          leg.n_stops ? `${leg.n_stops} stops` : "", fare),
        cover: "",
        detail: { from: stationName(s.from ?? leg.from_station), to: stationName(s.to ?? leg.to_station) },
        line,
        color: hexColor(s.color),
        min,
        end: lastPoint(s.path),
        hazards: hazardList(leg.hazards),
      });
    } else if (leg.mode === "train") {
      (leg.segments ?? []).forEach((s, j) => {
        const first = j === 0;
        const fareText = Number.isFinite(leg.fare) ? `${price([leg.fare, leg.fare])} fare` : "";
        rows.push({
          kind: "train",
          action: `Take the ${lineName(s.line)} to ${stationName(s.to)}`,
          meta: first ? joinMeta(`${Math.round(min)} min`, fareText) : "",
          cover: "",
          detail: { from: stationName(s.from), to: stationName(s.to) },
          line: s.line,
          color: hexColor(s.color),
          min: first ? min : 0,
          end: lastPoint(s.path),
          hazards: j === leg.segments.length - 1 ? hazardList(leg.hazards) : [],
        });
      });
    } else if (leg.mode === "ehail") {
      rows.push({
        kind: "ehail",
        action: `Grab/Bolt to ${walkTarget(legs, i)}`,
        meta: joinMeta(distance(leg.km || 0), `${Math.round(min)} min`, price(leg.rm)),
        cover: "",
        detail: null,
        line: null,
        color: null,
        min,
        end: lastPoint(leg.path),
        hazards: hazardList(leg.hazards),
      });
    } else {
      const pct = Math.round((leg.covered_share || 0) * 100);
      const walkability = [
        leg.steps === true && "steps",
        leg.width_class === "narrow" && "narrow path",
        leg.surface === "uneven" && "uneven surface",
        leg.surface === "unpaved" && "unpaved surface",
        leg.access_source === "report" && "(reported)",
      ].filter(Boolean);
      rows.push({
        kind: "walk",
        action: `Walk to ${walkTarget(legs, i)}`,
        meta: joinMeta(distance(leg.km || 0), `${Math.round(min)} min`, ...walkability),
        cover: pct > 0 ? `${pct}% covered` : "",
        detail: null,
        line: null,
        color: null,
        min,
        end: lastPoint(leg.path),
        hazards: hazardList(leg.hazards),
      });
    }
  });
  return rows;
}

export const MSG_MOBILITY = "Stairs, lifts and kerbs are not checked yet. Gomy only keeps walking short.";

// Notice styling: the fixed mobility line gets the neutral style, anything else the warning style.
export function noticeKind(text) {
  return text === MSG_MOBILITY ? "mobility" : "warning";
}

// One entry per distinct walk, Grab/Bolt or line, so the legend names what the strip shows.
export function legendEntries(parts) {
  const seen = new Map();
  for (const p of parts) {
    const label = p.mode === "walk" ? (p.covered ? "Walk, covered" : "Walk") : p.mode === "ehail" ? "Grab / Bolt" : lineName(p.line);
    if (!seen.has(label)) seen.set(label, p);
  }
  return [...seen.entries()];
}
