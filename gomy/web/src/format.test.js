import { describe, expect, it } from "vitest";
import { stationName, price, distance, stripParts, lineName, rainText, isRainy, walkStepText, noRouteFallback, MSG_NO_ROUTE, STRIP_INK, STRIP_BLUE } from "./format.js";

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
