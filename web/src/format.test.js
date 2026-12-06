import { describe, expect, it } from "vitest";
import { stationName, price, distance, stripParts, walkCoverSplit, coverSplitText, STRIP_TEAL, lineName, rainText, isRainy, walkStepText, noRouteFallback, MSG_NO_ROUTE, STRIP_INK, STRIP_BLUE, modeSummary, stripLabel, stepRows, noticeKind, MSG_MOBILITY, legendEntries, busLine, walkTarget,
  clockLabel, departLabel, hazardLabel, hazardBadges, hazardList, klLocalIso, departOptions, departBounds, resolveDepart, departKey, departError,
  DEPART_CHOICES, MSG_DEPART_PAST, MSG_DEPART_FAR } from "./format.js";

describe("stationName", () => {
  it("title-cases", () => {
    expect(stationName("PASAR SENI")).toBe("Pasar Seni");
    expect(stationName("KELANA JAYA")).toBe("Kelana Jaya");
  });
  it("keeps acronyms and digit tokens uppercase", () => {
    expect(stationName("KL SENTRAL")).toBe("KL Sentral");
    expect(stationName("KLCC")).toBe("KLCC");
    expect(stationName("SS 15")).toBe("SS 15");
    expect(stationName("PWTC LRT")).toBe("PWTC LRT");
    expect(stationName("SA SENTRAL")).toBe("SA Sentral");
    expect(stationName("UITM")).toBe("UITM");
    expect(stationName("TAMAN MELATI PPR")).toBe("Taman Melati PPR");
    expect(stationName("SRI PETALING B2")).toBe("Sri Petaling B2");
    expect(stationName("USJ 7 IOI KPJ UM TRX BRT KTM MRT PJ")).toBe("USJ 7 IOI KPJ UM TRX BRT KTM MRT PJ");
  });
  it("handles empty and odd spacing", () => {
    expect(stationName("")).toBe("");
    expect(stationName(null)).toBe("");
    expect(stationName("  bukit  bintang ")).toBe("Bukit Bintang");
  });
});

describe("price", () => {
  it("Free for zero", () => expect(price([0, 0])).toBe("Free"));
  it("single value, 2 dp only when fractional", () => {
    expect(price([1.6, 1.6])).toBe("about RM1.60");
    expect(price([1.7, 1.7])).toBe("about RM1.70");
    expect(price([10, 10])).toBe("about RM10");
  });
  it("ranges", () => expect(price([10, 19])).toBe("about RM10\u201319"));
  it("mixed fractional ranges round each end to whole RM", () => {
    expect(price([13.9, 21.9])).toBe("about RM14\u201322");
  });
  it("range that rounds to one value collapses", () => {
    expect(price([9.6, 10.4])).toBe("about RM10");
  });
  it("missing cost", () => expect(price(undefined)).toBe(""));
});

describe("distance", () => {
  it("metres under 1 km, to nearest 10 m", () => {
    expect(distance(0.06)).toBe("60 m");
    expect(distance(0.234)).toBe("230 m");
    expect(distance(0.996)).toBe("1.0 km");
  });
  it("km otherwise", () => {
    expect(distance(1.24)).toBe("1.2 km");
    expect(distance(1)).toBe("1.0 km");
  });
});

describe("stripParts", () => {
  const opt = {
    legs: [
      { mode: "walk", min: 4 },
      { mode: "train", min: 12, segments: [{ line: "Kelana Jaya", color: "#D50032", path: [[3, 101], [3.01, 101]] }] },
      { mode: "walk", min: 4 },
    ],
  };
  it("shares sum to 1 and follow minutes", () => {
    const p = stripParts(opt);
    expect(p).toHaveLength(3);
    expect(p[0]).toMatchObject({ mode: "walk", share: 0.2, color: STRIP_BLUE });
    expect(p[1]).toMatchObject({ mode: "train", share: 0.6, color: "#D50032", line: "Kelana Jaya" });
    expect(p.reduce((s, x) => s + x.share, 0)).toBeCloseTo(1);
  });
  it("ehail is ink", () => {
    const p = stripParts({ legs: [{ mode: "ehail", min: 10 }] });
    expect(p[0]).toMatchObject({ mode: "ehail", share: 1, color: STRIP_INK });
  });
  it("splits a multi-segment train leg by path length", () => {
    const p = stripParts({
      legs: [{ mode: "train", min: 10, segments: [
        { line: "A", color: "#111111", path: [[0, 0], [0, 0.01]] },
        { line: "B", color: "#222222", path: [[0, 0.01], [0, 0.04]] },
      ] }],
    });
    expect(p.map((x) => x.line)).toEqual(["A", "B"]);
    expect(p[0].share).toBeCloseTo(0.25);
    expect(p[1].share).toBeCloseTo(0.75);
  });
  it("copes with zero minutes and no legs", () => {
    expect(stripParts({ legs: [] })).toEqual([]);
    expect(stripParts({})).toEqual([]);
    const p = stripParts({ legs: [{ mode: "walk", min: 0 }, { mode: "walk", min: 0 }] });
    expect(p[0].share).toBeCloseTo(0.5);
  });
  it("splits a walk into covered and open-air parts", () => {
    const p = stripParts({ legs: [{ mode: "walk", min: 12, covered_share: 0.25 }, { mode: "ehail", min: 12 }] });
    expect(p).toHaveLength(3);
    expect(p[0]).toMatchObject({ mode: "walk", covered: true, color: STRIP_TEAL, min: 3 });
    expect(p[0].share).toBeCloseTo(0.125);
    expect(p[1]).toMatchObject({ mode: "walk", color: STRIP_BLUE, min: 9 });
    expect(p[1].covered).toBeUndefined();
    expect(p.reduce((s, x) => s + x.share, 0)).toBeCloseTo(1);
    expect(stripParts({ legs: [{ mode: "walk", min: 5, covered_share: 1 }] })).toHaveLength(1);
  });
});

describe("walk cover split", () => {
  it("adds up covered and open minutes across walk legs", () => {
    const o = { legs: [
      { mode: "walk", min: 6, covered_share: 0.5 },
      { mode: "train", min: 10 },
      { mode: "walk", min: 5, covered_share: 0 },
    ] };
    expect(walkCoverSplit(o)).toEqual({ covered: 3, open: 8, recorded: true });
    expect(coverSplitText(o)).toBe("3 min under cover \u00b7 8 min open-air");
  });
  it("words the edge cases", () => {
    expect(coverSplitText({ legs: [{ mode: "ehail", min: 10 }] })).toBe("");
    expect(coverSplitText({ legs: [{ mode: "walk", min: 7 }] })).toBe("7 min walking \u00b7 no cover recorded");
    expect(coverSplitText({ legs: [{ mode: "walk", min: 7, covered_share: 0 }] })).toBe("7 min open-air walking");
    expect(coverSplitText({ legs: [{ mode: "walk", min: 7, covered_share: 1 }] })).toBe("7 min walking, all under cover");
    expect(walkCoverSplit(null)).toEqual({ covered: 0, open: 0, recorded: false });
  });
});

describe("lineName", () => {
  it("adds Line when missing", () => {
    expect(lineName("Kelana Jaya")).toBe("Kelana Jaya Line");
    expect(lineName("Kelana Jaya Line")).toBe("Kelana Jaya Line");
    expect(lineName("KL Monorail")).toBe("KL Monorail");
    expect(lineName("Sunway BRT")).toBe("Sunway BRT");
  });
});

describe("stationName hyphens", () => {
  it("title-cases after hyphens", () => {
    expect(stationName("KUALA-LUMPUR")).toBe("Kuala-Lumpur");
    expect(stationName("ULU KLANG-KL")).toBe("Ulu Klang-KL");
  });
});

describe("rainText", () => {
  it("shows the server's trip summary when there is one", () => {
    expect(rainText({ known: true, raining: false, level: "watch", summary: "Rain likely from about 6pm" })).toBe("Rain likely from about 6pm");
    expect(rainText({ known: true, level: "ok", summary: "Dry for your trip" })).toBe("Dry for your trip");
    expect(rainText({ known: true, simulated: true, raining: true, level: "watch", summary: "Rain likely from about 5pm" })).toBe("Rain likely from about 5pm");
  });
  it("falls back when the summary is null or blank", () => {
    expect(rainText({ known: false, level: "ok", summary: null })).toBe("Weather unavailable");
    expect(rainText({ known: true, raining: true, summary: "  " })).toBe("Raining at your start now");
    expect(rainText({ simulated: true, summary: null })).toBe("Simulated rain");
  });
  it("never defaults to No rain when weather is missing or unknown", () => {
    expect(rainText(undefined)).toBe("Weather unavailable");
    expect(rainText(null)).toBe("Weather unavailable");
    expect(rainText({ known: false, raining: false })).toBe("Weather unavailable");
  });
  it("reports known weather", () => {
    expect(rainText({ known: true, raining: false })).toBe("No rain at your start now");
    expect(rainText({ known: true, raining: true })).toBe("Raining at your start now");
    expect(rainText({ known: true, simulated: true, raining: true })).toBe("Simulated rain");
  });
});

describe("walkStepText", () => {
  const train = { mode: "train", from_station: "PASAR SENI", segments: [{ from: "X", to: "Y" }] };
  it("names the next station, the destination or the pickup point", () => {
    const w = { mode: "walk", km: 0.4, min: 5.2 };
    expect(walkStepText([w, train], 0)).toBe("Walk 400 m to Pasar Seni (5 min)");
    expect(walkStepText([train, w], 1)).toBe("Walk 400 m to your destination (5 min)");
    expect(walkStepText([w], 0)).toBe("Walk 400 m to your destination (5 min)");
    expect(walkStepText([w, { mode: "ehail" }], 0)).toBe("Walk 400 m to the pickup point (5 min)");
  });
  it("falls back to the first segment's station", () => {
    const w = { mode: "walk", km: 1.26, min: 15 };
    expect(walkStepText([w, { mode: "train", segments: [{ from: "KL SENTRAL" }] }], 0)).toBe(
      "Walk 1.3 km to KL Sentral (15 min)",
    );
  });
});

describe("noRouteFallback", () => {
  it("is empty when the server already said it", () => {
    expect(noRouteFallback([MSG_NO_ROUTE])).toBe("");
    expect(noRouteFallback([])).toBe(MSG_NO_ROUTE);
    expect(noRouteFallback(undefined)).toBe(MSG_NO_ROUTE);
  });
});

describe("isRainy", () => {
  it("true when raining or simulated", () => {
    expect(isRainy({ raining: true })).toBe(true);
    expect(isRainy({ simulated: true })).toBe(true);
    expect(isRainy({ known: true, raining: false, simulated: true })).toBe(true);
    expect(isRainy({ known: true, raining: false, level: "watch" })).toBe(true);
    expect(isRainy({ known: true, raining: false, level: "warning" })).toBe(true);
  });
  it("false when dry, unknown or missing", () => {
    expect(isRainy({ known: true, raining: false })).toBe(false);
    expect(isRainy({ known: true, raining: false, level: "ok" })).toBe(false);
    expect(isRainy({ known: false })).toBe(false);
    expect(isRainy(null)).toBe(false);
    expect(isRainy(undefined)).toBe(false);
  });
});

describe("modeSummary", () => {
  it("walk-train-walk lists walk, the line, walk", () => {
    const m = modeSummary({
      legs: [
        { mode: "walk", min: 4 },
        { mode: "train", min: 12, segments: [{ line: "Kelana Jaya", color: "#D50032" }] },
        { mode: "walk", min: 4 },
      ],
    });
    expect(m).toEqual([
      { kind: "walk", label: "Walk" },
      { kind: "train", label: "Kelana Jaya Line", color: "#D50032" },
      { kind: "walk", label: "Walk" },
    ]);
  });
  it("ehail only", () => {
    expect(modeSummary({ legs: [{ mode: "ehail", min: 10 }] })).toEqual([{ kind: "ehail", label: "Grab/Bolt" }]);
  });
  it("two-line train leg gives one item per segment with a hex colour", () => {
    const m = modeSummary({
      legs: [{ mode: "train", min: 20, segments: [
        { line: "Kelana Jaya", color: "D50032" },
        { line: "Ampang", color: "#E57200" },
      ] }],
    });
    expect(m).toEqual([
      { kind: "train", label: "Kelana Jaya Line", color: "#D50032" },
      { kind: "train", label: "Ampang Line", color: "#E57200" },
    ]);
  });
  it("empty for no legs", () => expect(modeSummary({})).toEqual([]));
});

describe("stripLabel", () => {
  it("is empty for slivers under 12%", () => expect(stripLabel({ share: 0.11, min: 2 }, 3)).toBe(""));
  it("shows minutes with the unit when the strip has one part", () => {
    expect(stripLabel({ share: 1, min: 12.4 }, 1)).toBe("12 min");
  });
  it("shows bare rounded minutes when there are several parts", () => {
    expect(stripLabel({ share: 0.5, min: 12.6 }, 3)).toBe("13");
  });
});

describe("stepRows", () => {
  const legs = [
    { mode: "walk", km: 0.4, min: 5.2, covered_share: 0.25, path: [[101, 3], [101.001, 3.001]] },
    { mode: "train", min: 10, fare: 1.6, segments: [
      { line: "Kelana Jaya", color: "#D50032", from: "PASAR SENI", to: "MASJID JAMEK", path: [[0, 0], [0, 0.01]] },
      { line: "Ampang", color: "E57200", from: "MASJID JAMEK", to: "KLCC", path: [[0, 0.01], [0, 0.02]] },
    ] },
    { mode: "walk", km: 0.1, min: 2, covered_share: 0, path: [[0, 0], [0, 0.005]] },
  ];
  it("walk-train(2 segments)-walk", () => {
    expect(stepRows({ legs })).toEqual([
      { kind: "walk", action: "Walk to Pasar Seni", meta: "400 m · 5 min", cover: "25% covered", detail: null, line: null, color: null, min: 5.2, end: [101.001, 3.001], hazards: [] },
      { kind: "train", action: "Take the Kelana Jaya Line to Masjid Jamek", meta: "10 min · about RM1.60 fare", cover: "", detail: { from: "Pasar Seni", to: "Masjid Jamek" }, line: "Kelana Jaya", color: "#D50032", min: 10, end: [0, 0.01], hazards: [] },
      { kind: "train", action: "Take the Ampang Line to KLCC", meta: "", cover: "", detail: { from: "Masjid Jamek", to: "KLCC" }, line: "Ampang", color: "#E57200", min: 0, end: [0, 0.02], hazards: [] },
      { kind: "walk", action: "Walk to your destination", meta: "100 m · 2 min", cover: "", detail: null, line: null, color: null, min: 2, end: [0, 0.005], hazards: [] },
    ]);
  });
  it("includes walkability details as plain text in walk metadata", () => {
    const row = stepRows({ legs: [{
      mode: "walk", km: 0.4, min: 5, steps: true, width_class: "narrow", surface: "uneven", access_source: "report",
    }] })[0];
    expect(row.meta).toBe("400 m · 5 min · steps · narrow path · uneven surface · (reported)");
    expect(row.meta).not.toContain("verified");
  });
  it("includes unpaved surface in walk metadata", () => {
    expect(stepRows({ legs: [{ mode: "walk", km: 0.1, min: 1, surface: "unpaved" }] })[0].meta)
      .toBe("100 m · 1 min · unpaved surface");
  });
  it("ehail option", () => {
    const rows = stepRows({ legs: [
      { mode: "walk", km: 0.3, min: 4, path: [[0, 0], [0, 0.003]] },
      { mode: "ehail", km: 6, min: 12, rm: [12, 16], path: [[0, 0.003], [0, 0.06]] },
    ] });
    expect(rows).toEqual([
      { kind: "walk", action: "Walk to the pickup point", meta: "300 m · 4 min", cover: "", detail: null, line: null, color: null, min: 4, end: [0, 0.003], hazards: [] },
      { kind: "ehail", action: "Grab/Bolt to your destination", meta: "6.0 km · 12 min · about RM12–16", cover: "", detail: null, line: null, color: null, min: 12, end: [0, 0.06], hazards: [] },
    ]);
  });
  it("train first-segment meta is only minutes when fare is not a number", () => {
    const rows = stepRows({ legs: [{ mode: "train", min: 8, segments: [{ line: "Ampang", from: "A", to: "B", color: "#E57200" }] }] });
    expect(rows[0].meta).toBe("8 min");
  });
  it("end is null without a path", () => {
    expect(stepRows({ legs: [{ mode: "walk", km: 0.1, min: 1 }] })[0].end).toBeNull();
  });
  it("empty for no legs", () => expect(stepRows({})).toEqual([]));
  it("puts a leg's hazards on its last row", () => {
    const rain = { kind: "rain", level: "watch", at: "2026-12-05T17:40:00+08:00", text: "Rain likely around 5:40pm on your 600 m walk to Pasar Seni." };
    const flood = { kind: "downpour", level: "warning", at: "2026-12-05T18:00:00+08:00", text: "Heavy rain around 6pm. Roads may flood and rides may be slow." };
    const rows = stepRows({ legs: [
      { ...legs[0], hazards: [rain] },
      { ...legs[1], hazards: [flood] },
      { mode: "ehail", km: 6, min: 12, rm: [12, 16], hazards: [flood, null] },
    ] });
    expect(rows.map((r) => r.hazards)).toEqual([[rain], [], [flood], [flood]]);
  });
});

describe("noticeKind", () => {
  it("mobility for the fixed mobility notice, warning otherwise", () => {
    expect(noticeKind(MSG_MOBILITY)).toBe("mobility");
    expect(noticeKind("Something else went wrong.")).toBe("warning");
  });
});

describe("legendEntries", () => {
  it("walk-train(2 lines)-walk gives Walk and each line once, in order", () => {
    const parts = stripParts({
      legs: [
        { mode: "walk", min: 4 },
        { mode: "train", min: 20, segments: [
          { line: "Kelana Jaya", color: "#D50032", path: [[0, 0], [0, 0.01]] },
          { line: "Ampang", color: "#E57200", path: [[0, 0.01], [0, 0.02]] },
        ] },
        { mode: "walk", min: 4 },
      ],
    });
    expect(legendEntries(parts).map(([label]) => label)).toEqual(["Walk", "Kelana Jaya Line", "Ampang Line"]);
  });
  it("Grab / Bolt label for an ehail leg", () => {
    const parts = stripParts({ legs: [{ mode: "walk", min: 2 }, { mode: "ehail", min: 10 }] });
    expect(legendEntries(parts).map(([label]) => label)).toEqual(["Walk", "Grab / Bolt"]);
  });
  it("empty for no parts", () => expect(legendEntries([])).toEqual([]));
});

describe("clockLabel", () => {
  it("reads 12-hour times straight from the ISO string", () => {
    expect(clockLabel("2026-12-05T17:40:00+08:00")).toBe("5:40pm");
    expect(clockLabel("2026-12-05T18:00:00+08:00")).toBe("6pm");
    expect(clockLabel("2026-12-05T12:00:00+08:00")).toBe("12pm");
    expect(clockLabel("2026-12-05T00:05:00+08:00")).toBe("12:05am");
    expect(clockLabel("2026-12-05T09:30")).toBe("9:30am");
    expect(clockLabel("2026-12-05T11:59:00Z")).toBe("11:59am");
  });
  it("is empty for missing or odd input", () => {
    expect(clockLabel(undefined)).toBe("");
    expect(clockLabel(null)).toBe("");
    expect(clockLabel("")).toBe("");
    expect(clockLabel("soon")).toBe("");
    expect(clockLabel("2026-12-05T25:00")).toBe("");
  });
});

describe("departLabel", () => {
  const d = "2026-12-05T17:30:00+08:00";
  const a = "2026-12-05T18:05:00+08:00";
  it("joins leave and arrive", () => {
    expect(departLabel(d, a)).toBe("Leave 5:30pm \u00b7 Arrive 6:05pm");
    expect(departLabel(d, a, "2026-12-05")).toBe("Leave 5:30pm \u00b7 Arrive 6:05pm");
  });
  it("drops a missing half, and is empty for old responses", () => {
    expect(departLabel(d, undefined)).toBe("Leave 5:30pm");
    expect(departLabel(undefined, a)).toBe("Arrive 6:05pm");
    expect(departLabel(undefined, undefined)).toBe("");
    expect(departLabel(null, "")).toBe("");
  });
  it("names the weekday for a time on another day", () => {
    expect(departLabel("2026-12-06T09:00:00+08:00", "2026-12-06T09:45:00+08:00", "2026-12-05")).toBe("Leave Sun 9am \u00b7 Arrive Sun 9:45am");
    expect(departLabel("2026-12-05T23:40:00+08:00", "2026-12-06T00:20:00+08:00", "2026-12-05")).toBe("Leave 11:40pm \u00b7 Arrive Sun 12:20am");
  });
});

describe("hazardLabel", () => {
  it("names each kind in words", () => {
    expect(["rain", "downpour", "storm", "heat", "uv", "haze", "wind"].map(hazardLabel)).toEqual(
      ["Rain", "Heavy rain", "Storm", "Hot", "High UV", "Haze", "Windy"],
    );
    expect(hazardLabel("fog")).toBe("Weather");
    expect(hazardLabel(undefined)).toBe("Weather");
  });
});

describe("hazardBadges", () => {
  const h = (kind, level) => ({ kind, level, at: "2026-12-05T18:00:00+08:00", text: kind });
  it("puts warnings first and keeps server order otherwise, up to max", () => {
    const option = { hazards: [h("rain", "watch"), h("storm", "warning"), h("uv", "watch")] };
    expect(hazardBadges(option)).toEqual([
      { kind: "storm", label: "Storm", level: "warning" },
      { kind: "rain", label: "Rain", level: "watch" },
    ]);
    expect(hazardBadges(option, 3).map((b) => b.label)).toEqual(["Storm", "Rain", "High UV"]);
    expect(hazardBadges({ hazards: [h("haze", "watch"), h("wind", "watch")] }).map((b) => b.label)).toEqual(["Haze", "Windy"]);
  });
  it("shows one badge per label", () => {
    expect(hazardBadges({ hazards: [h("heat", "warning"), h("heat", "watch"), h("rain", "watch")] }).map((b) => b.label)).toEqual(["Hot", "Rain"]);
  });
  it("tolerates old and odd responses", () => {
    expect(hazardBadges({})).toEqual([]);
    expect(hazardBadges(undefined)).toEqual([]);
    expect(hazardBadges({ hazards: null })).toEqual([]);
    expect(hazardBadges({ hazards: [null, {}, h("wind", "odd")] })).toEqual([{ kind: "wind", label: "Windy", level: "watch" }]);
  });
});

describe("hazardList", () => {
  it("keeps only hazards with a kind", () => {
    expect(hazardList(undefined)).toEqual([]);
    expect(hazardList("rain")).toEqual([]);
    expect(hazardList([null, { kind: "rain" }])).toEqual([{ kind: "rain" }]);
  });
});

describe("klLocalIso", () => {
  it("formats in KL time whatever the device zone", () => {
    expect(klLocalIso(new Date("2026-12-05T09:30:00Z"))).toBe("2026-12-05T17:30");
    expect(klLocalIso(new Date("2026-12-05T16:05:59Z"))).toBe("2026-12-06T00:05");
    expect(klLocalIso(new Date("2026-12-31T16:00:00Z"))).toBe("2027-01-01T00:00");
    expect(klLocalIso(new Date("2026-12-05T04:00:00Z"))).toBe("2026-12-05T12:00");
  });
});

describe("departure choices", () => {
  const now = new Date("2026-12-05T09:30:20Z"); // 5:30pm in KL
  it("lists the chips with what each sends", () => {
    expect(departOptions(now)).toEqual([
      { id: "now", label: "Now", depart: null },
      { id: "in30", label: "In 30 min", minutes: 30, depart: "2026-12-05T18:00" },
      { id: "in60", label: "In 1 hour", minutes: 60, depart: "2026-12-05T18:30" },
      { id: "pick", label: "Pick a time", depart: null },
    ]);
    expect(DEPART_CHOICES.map((c) => c.label)).toEqual(["Now", "In 30 min", "In 1 hour", "Pick a time"]);
  });
  it("bounds the picker to now .. now + 72 h", () => {
    expect(departBounds(now)).toEqual({ min: "2026-12-05T17:30", max: "2026-12-08T17:30" });
  });
  it("resolves a choice to a depart string or null", () => {
    expect(resolveDepart("now", "", now)).toBeNull();
    expect(resolveDepart("in30", "", now)).toBe("2026-12-05T18:00");
    expect(resolveDepart("in60", "2026-12-06T08:00", now)).toBe("2026-12-05T18:30");
    expect(resolveDepart("pick", "2026-12-06T08:00", now)).toBe("2026-12-06T08:00");
    expect(resolveDepart("pick", "", now)).toBeNull();
    expect(resolveDepart("bogus", "", now)).toBeNull();
  });
  it("keys only on what the user asked for", () => {
    expect(departKey("now", "2026-12-06T08:00")).toBe("now");
    expect(departKey("pick", "")).toBe("now");
    expect(departKey("pick", "2026-12-06T08:00")).toBe("at:2026-12-06T08:00");
    expect(departKey("in30", "")).toBe("in30");
    expect(departKey("bogus", "")).toBe("now");
  });
  it("checks a picked time against the server's range", () => {
    expect(departError("", now)).toBe("");
    expect(departError("2026-12-05T17:25", now)).toBe("");
    expect(departError("2026-12-05T17:10", now)).toBe(MSG_DEPART_PAST);
    expect(departError("2026-12-08T17:30", now)).toBe("");
    expect(departError("2026-12-08T17:31", now)).toBe(MSG_DEPART_FAR);
  });
});

describe("bus legs", () => {
  const busLeg = {
    mode: "bus", min: 15, ride_min: 12, wait_min: 3, n_stops: 6, rm: [1, 3], fare_estimated: true,
    board_at: "2026-12-07T07:42:00+08:00", route: "T789",
    segments: [{ line: "T789", color: "E11D48", from: "KL SENTRAL", to: "PAVILION KL", path: [[3.1, 101.6], [3.2, 101.7]] }],
    from_station: "KL SENTRAL", to_station: "PAVILION KL",
  };
  const option = {
    legs: [
      { mode: "walk", min: 5, km: 0.4, path: [[3.1, 101.6]] },
      busLeg,
      { mode: "walk", min: 3, km: 0.2, path: [[3.2, 101.7]] },
    ],
  };

  it("names the bus and its stops", () => {
    expect(lineName(busLine("T789"))).toBe("Bus T789");
    expect(walkTarget(option.legs, 0)).toBe("KL Sentral");
    const rows = stepRows(option);
    expect(rows[1].kind).toBe("bus");
    expect(rows[1].action).toBe("Take Bus T789 to Pavilion KL");
    expect(rows[1].meta).toBe("Next bus 7:42am · 12 min ride · 6 stops · about RM1–3 fare (estimate)");
    expect(rows[1].color).toBe("#E11D48");
  });

  it("shows the bus in the strip, legend and summary", () => {
    const parts = stripParts(option);
    expect(parts.map((p) => p.mode)).toEqual(["walk", "bus", "walk"]);
    expect(legendEntries(parts).map(([l]) => l)).toEqual(["Walk", "Bus T789"]);
    expect(modeSummary(option).map((m) => m.label)).toEqual(["Walk", "Bus T789", "Walk"]);
  });
});
