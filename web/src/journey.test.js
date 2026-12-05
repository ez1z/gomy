import { describe, expect, it } from "vitest";
import { advanceStep, announcement, distanceM, endPoints, remainingMin } from "./journey.js";

const KL_SENTRAL = [3.1339, 101.6869];
const BUKIT_BINTANG = [3.1466, 101.7104];

describe("distanceM", () => {
  it("is zero for the same point", () => {
    expect(distanceM(KL_SENTRAL, KL_SENTRAL)).toBe(0);
  });
  it("gives about 2.9 km from KL Sentral to Bukit Bintang (within 0.2 km)", () => {
    const d = distanceM(KL_SENTRAL, BUKIT_BINTANG);
    expect(d).toBeGreaterThan(2700);
    expect(d).toBeLessThan(3100);
  });
  it("is symmetric", () => {
    expect(distanceM(KL_SENTRAL, BUKIT_BINTANG)).toBeCloseTo(distanceM(BUKIT_BINTANG, KL_SENTRAL), 6);
  });
  it("gives about 111 km per degree of latitude", () => {
    expect(distanceM([3, 101], [4, 101])).toBeGreaterThan(110500);
    expect(distanceM([3, 101], [4, 101])).toBeLessThan(111500);
  });
});

describe("endPoints", () => {
  const to = { lat: 3.2, lon: 101.8 };

  it("keeps the end points that are already set", () => {
    const rows = [{ end: [1, 1] }, { end: [2, 2] }];
    expect(endPoints(rows, to)).toEqual([[1, 1], [2, 2]]);
  });
  it("fills a missing end from the next row's end", () => {
    const rows = [{ end: null }, { end: [2, 2] }];
    expect(endPoints(rows, to)).toEqual([[2, 2], [2, 2]]);
  });
  it("fills forward across several missing ends", () => {
    const rows = [{ end: null }, { end: null }, { end: [5, 5] }, { end: null }];
    expect(endPoints(rows, to)).toEqual([[5, 5], [5, 5], [5, 5], [3.2, 101.8]]);
  });
  it("uses the destination for a last row with no end", () => {
    const rows = [{ end: [1, 1] }, { end: null }];
    expect(endPoints(rows, to)).toEqual([[1, 1], [3.2, 101.8]]);
  });
  it("returns an empty list for no rows", () => {
    expect(endPoints([], to)).toEqual([]);
  });
});

describe("advanceStep", () => {
  // Three points roughly 1 km apart along a line.
  const ends = [[3.0, 101.0], [3.009, 101.0], [3.018, 101.0]];
  const atFirst = ends[0];

  it("does not advance when far from the current end", () => {
    expect(advanceStep(0, ends, [3.1, 101.0])).toBe(0);
  });
  it("advances when within the radius of the current end", () => {
    expect(advanceStep(0, ends, atFirst)).toBe(1);
  });
  it("respects a custom radius", () => {
    const near = [3.0003, 101.0]; // about 33 m from ends[0]
    expect(advanceStep(0, ends, near, 20)).toBe(0);
    expect(advanceStep(0, ends, near, 40)).toBe(1);
  });
  it("skips several rows when one fix is near all of them", () => {
    const close = [[3.0, 101.0], [3.0001, 101.0], [3.0002, 101.0], [3.5, 101.0]];
    expect(advanceStep(0, close, [3.0001, 101.0])).toBe(3);
  });
  it("never goes backwards", () => {
    expect(advanceStep(2, ends, atFirst)).toBe(2);
  });
  it("is capped at ends.length", () => {
    expect(advanceStep(2, ends, ends[2])).toBe(3);
    expect(advanceStep(3, ends, ends[2])).toBe(3);
    expect(advanceStep(5, ends, ends[2])).toBe(3);
  });
  it("does not advance without a position", () => {
    expect(advanceStep(0, ends, null)).toBe(0);
  });
});

describe("remainingMin", () => {
  const rows = [{ min: 4.2 }, { min: 10 }, { min: 3.6 }];
  it("sums from the given index and rounds", () => {
    expect(remainingMin(rows, 0)).toBe(18);
    expect(remainingMin(rows, 1)).toBe(14);
  });
  it("is zero at or past the end", () => {
    expect(remainingMin(rows, 3)).toBe(0);
    expect(remainingMin(rows, 9)).toBe(0);
  });
  it("treats a missing minute value as zero", () => {
    expect(remainingMin([{ min: undefined }, { min: 5 }], 0)).toBe(5);
  });
});

describe("announcement", () => {
  it("names the step and its meta", () => {
    expect(announcement("following", "Walk to Pasar Seni", "400 m · 5 min")).toBe("Walk to Pasar Seni. 400 m · 5 min");
  });
  it("gives the step alone when there is no meta", () => {
    expect(announcement("waiting", "You have arrived", "")).toBe("You have arrived");
  });
  it("gives the location error instead of the step", () => {
    expect(announcement("blocked", "Walk to Pasar Seni", "400 m")).toBe("Location is blocked");
    expect(announcement("failed", "Walk to Pasar Seni", "")).toBe("Can't find your location");
    expect(announcement("unavailable", "Walk to Pasar Seni", "")).toBe("This browser can't share your location.");
  });
  it("does not change with the status while waiting or following", () => {
    expect(announcement("waiting", "A", "B")).toBe(announcement("following", "A", "B"));
  });
});
