import { describe, expect, it } from "vitest";
import { suggestPlaces } from "./places.js";

describe("suggestPlaces", () => {
  it("needs two characters", () => {
    expect(suggestPlaces("k")).toEqual([]);
  });
  it("puts landmarks and prefix matches first", () => {
    const out = suggestPlaces("klcc");
    expect(out[0].name).toBe("KLCC");
    expect(out[0].detail).toBe("Petronas Twin Towers");
  });
  it("finds stations by a later word and dedupes names", () => {
    const names = suggestPlaces("bintang").map((p) => p.name);
    expect(names).toContain("Bukit Bintang");
    expect(new Set(names).size).toBe(names.length);
  });
  it("matches aliases", () => {
    expect(suggestPlaces("petronas")[0].name).toBe("KLCC");
  });
  it("caps the list", () => {
    expect(suggestPlaces("ba", 3).length).toBeLessThanOrEqual(3);
  });
});
