import { describe, expect, it } from "vitest";
import { stationName, price, distance, stripParts, lineName, rainText, isRainy, walkStepText, noRouteFallback, MSG_NO_ROUTE, STRIP_INK, STRIP_BLUE, modeSummary, stripLabel, stepRows, noticeKind, MSG_MOBILITY, legendEntries } from "./format.js";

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
  });
  it("false when dry, unknown or missing", () => {
    expect(isRainy({ known: true, raining: false })).toBe(false);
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
      { kind: "walk", action: "Walk to Pasar Seni", meta: "400 m · 5 min", cover: "25% covered", detail: null, line: null, color: null, min: 5.2, end: [101.001, 3.001] },
      { kind: "train", action: "Take the Kelana Jaya Line to Masjid Jamek", meta: "10 min · about RM1.60 fare", cover: "", detail: { from: "Pasar Seni", to: "Masjid Jamek" }, line: "Kelana Jaya", color: "#D50032", min: 10, end: [0, 0.01] },
      { kind: "train", action: "Take the Ampang Line to KLCC", meta: "", cover: "", detail: { from: "Masjid Jamek", to: "KLCC" }, line: "Ampang", color: "#E57200", min: 0, end: [0, 0.02] },
      { kind: "walk", action: "Walk to your destination", meta: "100 m · 2 min", cover: "", detail: null, line: null, color: null, min: 2, end: [0, 0.005] },
    ]);
  });
  it("ehail option", () => {
    const rows = stepRows({ legs: [
      { mode: "walk", km: 0.3, min: 4, path: [[0, 0], [0, 0.003]] },
      { mode: "ehail", km: 6, min: 12, rm: [12, 16], path: [[0, 0.003], [0, 0.06]] },
    ] });
    expect(rows).toEqual([
      { kind: "walk", action: "Walk to the pickup point", meta: "300 m · 4 min", cover: "", detail: null, line: null, color: null, min: 4, end: [0, 0.003] },
      { kind: "ehail", action: "Grab/Bolt to your destination", meta: "6.0 km · 12 min · about RM12–16", cover: "", detail: null, line: null, color: null, min: 12, end: [0, 0.06] },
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
