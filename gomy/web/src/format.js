// Pure display helpers for the results screen.

export const STRIP_BLUE = "#1D4ED8";
export const STRIP_INK = "#13213C";

const KEEP_UPPER = new Set(["KL", "KLCC", "LRT", "MRT", "BRT", "KTM", "UM", "TRX", "PPR", "IOI", "KPJ", "USJ", "SS", "PJ", "PWTC", "UITM", "UPM", "UOB", "CBP", "SA"]);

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

// Weather line. Never claims "No rain" unless the server said it knows.
export function rainText(weather) {
  if (weather?.simulated) return "Simulated rain";
  if (!weather || weather.known === false) return "Weather unavailable";
  if (weather.raining) return "Raining at your start now";
  return "No rain at your start now";
}

// Rain styling applies to real rain and to the simulated demo rain.
export function isRainy(weather) {
  return !!(weather?.raining || weather?.simulated);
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
export function lineName(line) {
  const l = String(line ?? "").trim();
  if (!l) return "train";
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
    if (leg.mode === "train") {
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
      parts.push({ mode: "walk", share: sh, color: STRIP_BLUE, min: leg.min || 0 });
    }
  }
  return parts;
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
  if (next.mode === "train") {
    const st = next.from_station ?? next.segments?.[0]?.from;
    return st ? stationName(st) : "the station";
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
    if (leg.mode === "train") {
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

// Rows for the expanded "Steps" list of the selected option.
export function stepRows(option) {
  const legs = option?.legs ?? [];
  const rows = [];
  legs.forEach((leg, i) => {
    const min = leg.min || 0;
    if (leg.mode === "train") {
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
      });
    } else {
      const pct = Math.round((leg.covered_share || 0) * 100);
      rows.push({
        kind: "walk",
        action: `Walk to ${walkTarget(legs, i)}`,
        meta: joinMeta(distance(leg.km || 0), `${Math.round(min)} min`),
        cover: pct > 0 ? `${pct}% covered` : "",
        detail: null,
        line: null,
        color: null,
        min,
        end: lastPoint(leg.path),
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
    const label = p.mode === "walk" ? "Walk" : p.mode === "ehail" ? "Grab / Bolt" : lineName(p.line);
    if (!seen.has(label)) seen.set(label, p);
  }
  return [...seen.entries()];
}
