import { describe, expect, it } from "vitest";
import { chipRain, parseHourly, rainAdvice, rainLevel, ribbonCells, wetWalkMinutes, windowRain } from "./weather.js";

// 2026-12-05 16:00 KL = 08:00 UTC
const H0 = Date.UTC(2026, 11, 5, 8) / 1000;
const rows = (probs) => probs.map((p, i) => ({ t: H0 + i * 3600, prob: p, precip: p >= 60 ? 1 : 0, code: p >= 90 ? 95 : 1, feels: 30 }));

describe("rainLevel", () => {
  it("grades by chance, amount and storm code", () => {
    expect(rainLevel({ prob: 10, precip: 0, code: 1 })).toBe("dry");
    expect(rainLevel({ prob: 35, precip: 0, code: 1 })).toBe("light");
    expect(rainLevel({ prob: 40, precip: 0.8, code: 61 })).toBe("rain");
    expect(rainLevel({ prob: 20, precip: 0.8, code: 61 })).toBe("dry");
    expect(rainLevel({ prob: 13, precip: 0.1, code: 51 })).toBe("dry");
    expect(rainLevel({ prob: 10, precip: 2, code: 63 })).toBe("light");
    expect(rainLevel({ prob: null, precip: 0.2, code: 51 })).toBe("light");
    expect(rainLevel({ prob: 10, precip: 0, code: 95 })).toBe("dry");
    expect(rainLevel({ prob: 80, precip: 2, code: 95 })).toBe("storm");
    expect(rainLevel(null)).toBe("unknown");
  });
});

describe("parseHourly", () => {
  it("zips columns and drops bad times", () => {
    const out = parseHourly({ hourly: { time: [H0 + 3600, H0, "x"], precipitation_probability: [50, 10, 1], precipitation: [0.2, 0, 0], weather_code: [61, 1, 1], apparent_temperature: [31, 30, 29] } });
    expect(out.map((r) => r.t)).toEqual([H0, H0 + 3600]);
    expect(out[1]).toMatchObject({ prob: 50, precip: 0.2, code: 61 });
  });
  it("returns [] for junk", () => {
    expect(parseHourly(null)).toEqual([]);
    expect(parseHourly({ hourly: {} })).toEqual([]);
  });
});

describe("windowRain", () => {
  it("takes the worst hour that overlaps the window", () => {
    const r = rows([10, 70, 20]);
    expect(windowRain(r, H0 + 1800, H0 + 3700).level).toBe("rain");
    expect(windowRain(r, H0, H0 + 1800).level).toBe("dry");
    expect(windowRain([], H0, H0 + 60).level).toBe("unknown");
  });
});

describe("ribbonCells", () => {
  it("starts an hour before departure and marks the trip hours", () => {
    const r = rows([0, 10, 70, 20, 0, 0, 0, 0]);
    const cells = ribbonCells(r, H0 + 3600 + 600, H0 + 2 * 3600 + 900, 5, H0 + 3600);
    expect(cells[0].t).toBe(H0);
    expect(cells[0].label).toBe("4pm");
    expect(cells.filter((c) => c.inTrip).map((c) => c.label)).toEqual(["5pm", "6pm"]);
    expect(cells.find((c) => c.isNow).label).toBe("5pm");
  });
});

describe("rainAdvice", () => {
  it("says dry when the trip is dry, and warns about rain after arrival", () => {
    const r = rows([0, 0, 80, 80]);
    const a = rainAdvice(r, H0, H0 + 1800, H0);
    expect(a.level).toBe("dry");
    expect(a.tip).toMatch(/Rain likely from 6pm/);
  });
  it("suggests leaving earlier to beat the rain", () => {
    const r = rows([0, 0, 80, 80, 80, 80, 80]);
    const a = rainAdvice(r, H0 + 2 * 3600, H0 + 2 * 3600 + 1200, H0);
    expect(a.level).toBe("rain");
    expect(a.title).toMatch(/Rain likely as you leave \(80%\)/);
    expect(rainAdvice(r, H0 + 2 * 3600 - 1200, H0 + 2 * 3600 + 600, H0).title).toMatch(/around 6pm/);
    expect(a.betterDepart).toBeLessThan(H0 + 2 * 3600);
    expect(a.tip).toMatch(/^Leave at /);
  });
  it("says showers possible, not rain likely, at a middling chance", () => {
    const r = [0, 0, 43, 43].map((p, i) => ({ t: H0 + i * 3600, prob: p, precip: p ? 0.8 : 0, code: p ? 61 : 1 }));
    expect(rainAdvice(r, H0, H0 + 1800, H0).tip).toMatch(/^Showers possible from 6pm/);
    const a = rainAdvice(r, H0 + 2 * 3600, H0 + 2 * 3600 + 1200, H0);
    expect(a.level).toBe("rain");
    expect(a.title).toBe("Showers possible as you leave (43%)");
  });
  it("falls back to route advice when no dry slot is near", () => {
    const r = rows([90, 90, 90, 90, 90, 90, 90, 90, 90]);
    const a = rainAdvice(r, H0 + 3600, H0 + 4800, H0 + 3600);
    expect(a.level).toBe("storm");
    expect(a.betterDepart).toBeNull();
    expect(a.tip).toMatch(/covered walkways/);
  });
  it("is null without data", () => {
    expect(rainAdvice([], H0, H0 + 60)).toBeNull();
  });
});

describe("wetWalkMinutes", () => {
  const iso = (t) => new Date(t * 1000).toISOString();

  it("counts open walking during wet hours", () => {
    const r = rows([80, 0]);
    const option = {
      legs: [
        { mode: "walk", min: 10, covered_share: 0.5, start: iso(H0), end: iso(H0 + 600) },
        { mode: "train", min: 10, start: iso(H0 + 600), end: iso(H0 + 1200) },
        { mode: "walk", min: 4, covered_share: 0, start: iso(H0 + 3700), end: iso(H0 + 3940) },
      ],
    };
    expect(wetWalkMinutes(option, r)).toBe(5);
  });

  it("counts only the partial overlap with a wet hour", () => {
    const option = { legs: [{ mode: "walk", start: iso(H0 + 1800), end: iso(H0 + 4500) }] };
    expect(wetWalkMinutes(option, rows([80, 0]))).toBe(30);
  });

  it("applies covered share to the wet overlap only", () => {
    const option = { legs: [{ mode: "walk", covered_share: 0.5, start: iso(H0 + 1800), end: iso(H0 + 4500) }] };
    expect(wetWalkMinutes(option, rows([80, 0]))).toBe(15);
  });

  it("counts the full duration across consecutive wet hours", () => {
    const option = { legs: [{ mode: "walk", start: iso(H0), end: iso(H0 + 90 * 60) }] };
    expect(wetWalkMinutes(option, rows([80, 80]))).toBe(90);
  });

  it("counts a wet hour when a leg starts at its boundary", () => {
    const option = { legs: [{ mode: "walk", start: iso(H0 + 3600), end: iso(H0 + 3600 + 600) }] };
    expect(wetWalkMinutes(option, rows([0, 80]))).toBe(10);
  });
});

describe("chipRain", () => {
  it("labels the hour", () => {
    const r = rows([10, 70]);
    expect(chipRain(r, H0 + 60).text).toBe("Dry");
    expect(chipRain(r, H0 + 3660).text).toBe("Rain 70%");
    expect(chipRain([], H0).text).toBe("");
  });
});
