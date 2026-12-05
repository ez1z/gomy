import { describe, expect, it } from "vitest";
import { DEMO_TRIPS, activeDemo, inKlangValley, inServiceArea } from "./geo.js";

describe("inKlangValley", () => {
  it("accepts KL and the bounds edges", () => {
    expect(inKlangValley(3.139, 101.6869)).toBe(true);
    expect(inKlangValley(2.5, 101.2)).toBe(true);
    expect(inKlangValley(3.6, 102.0)).toBe(true);
  });
  it("rejects places outside", () => {
    expect(inKlangValley(1.3521, 103.8198)).toBe(false); // Singapore
    expect(inKlangValley(3.139, 100.5)).toBe(false);
    expect(inKlangValley(3.61, 101.6)).toBe(false);
    expect(inKlangValley(2.49, 101.6)).toBe(false);
    expect(inKlangValley(3.1, 102.01)).toBe(false);
  });
  it("rejects non-numbers", () => {
    expect(inKlangValley(NaN, 101.6)).toBe(false);
    expect(inKlangValley(undefined, 101.6)).toBe(false);
  });
});

describe("DEMO_TRIPS", () => {
  it("has the three trips, all inside the valley", () => {
    expect(DEMO_TRIPS.map((t) => t.label)).toEqual([
      "APU to KLCC",
      "KL Sentral to Bukit Bintang",
      "UM to Bukit Bintang",
    ]);
    for (const t of DEMO_TRIPS) {
      expect(inKlangValley(t.from.lat, t.from.lon)).toBe(true);
      expect(inKlangValley(t.to.lat, t.to.lon)).toBe(true);
    }
  });
});

describe("activeDemo", () => {
  const [apu, sentral] = DEMO_TRIPS;
  it("returns the label when both places match a demo trip", () => {
    expect(activeDemo(apu.from, apu.to)).toBe("APU to KLCC");
    expect(activeDemo({ ...sentral.from }, { ...sentral.to })).toBe("KL Sentral to Bukit Bintang");
  });
  it("matches within 1e-6 on lat and lon", () => {
    const f = { lat: apu.from.lat + 5e-7, lon: apu.from.lon - 5e-7 };
    expect(activeDemo(f, apu.to)).toBe("APU to KLCC");
    expect(activeDemo({ lat: apu.from.lat + 1e-5, lon: apu.from.lon }, apu.to)).toBe(null);
  });
  it("returns null for a reversed pair", () => {
    expect(activeDemo(apu.to, apu.from)).toBe(null);
  });
  it("returns null when a place is missing", () => {
    expect(activeDemo(null, apu.to)).toBe(null);
    expect(activeDemo(apu.from, null)).toBe(null);
    expect(activeDemo(null, null)).toBe(null);
  });
});

describe("inServiceArea", () => {
  it("takes places anywhere in Malaysia", () => {
    expect(inServiceArea(3.139, 101.6869)).toBe(true); // KL
    expect(inServiceArea(5.4141, 100.3288)).toBe(true); // George Town
    expect(inServiceArea(1.4927, 103.7414)).toBe(true); // Johor Bahru
    expect(inServiceArea(1.5535, 110.3593)).toBe(true); // Kuching
    expect(inServiceArea(5.9804, 116.0735)).toBe(true); // Kota Kinabalu
  });
  it("rejects places outside and bad numbers", () => {
    expect(inServiceArea(13.7563, 100.5018)).toBe(false); // Bangkok
    expect(inServiceArea(-6.2, 106.8)).toBe(false); // Jakarta
    expect(inServiceArea(NaN, 101.6)).toBe(false);
  });
});
