import { describe, expect, it } from "vitest";
import { bestOrder, chainM, departAfter, moveStop, stayLabel } from "./stops.js";

const p = (name, lat, lon) => ({ name, lat, lon });
const from = p("A", 3.10, 101.60);
const to = p("E", 3.10, 101.70);
const s = (name, lon) => ({ id: name, place: p(name, 3.10, lon), stay: 30 });

describe("stops", () => {
  it("puts stops in the order with the least travel", () => {
    const stops = [s("far", 101.68), s("near", 101.62), s("mid", 101.65)];
    expect(bestOrder(from, stops, to).map((x) => x.id)).toEqual(["near", "mid", "far"]);
  });
  it("keeps the order when it is already best or there is one stop", () => {
    const stops = [s("near", 101.62), s("far", 101.68)];
    expect(bestOrder(from, stops, to)).toBe(stops);
    expect(bestOrder(from, [stops[1]], to)).toEqual([stops[1]]);
  });
  it("measures the chain through every stop", () => {
    expect(chainM(from, [s("x", 101.65)], to)).toBeCloseTo(chainM(from, [], to), -1);
    expect(chainM(from, [s("back", 101.55)], to)).toBeGreaterThan(chainM(from, [], to) + 5000);
  });
  it("moves a stop up or down, never off the ends", () => {
    const stops = [s("a", 1), s("b", 2), s("c", 3)];
    expect(moveStop(stops, 0, 1).map((x) => x.id)).toEqual(["b", "a", "c"]);
    expect(moveStop(stops, 2, -1).map((x) => x.id)).toEqual(["a", "c", "b"]);
    expect(moveStop(stops, 0, -1)).toBe(stops);
    expect(moveStop(stops, 2, 1)).toBe(stops);
  });
  it("leaves a stop after the stay, in Kuala Lumpur time", () => {
    expect(departAfter("2026-12-06T09:40:00+08:00", 30)).toBe("2026-12-06T10:10");
    expect(departAfter("2026-12-06T23:50:00+08:00", 15)).toBe("2026-12-07T00:05");
    expect(departAfter(null, 30)).toBe(null);
  });
  it("names the stay", () => {
    expect(stayLabel(60)).toBe("1 hour");
    expect(stayLabel(45)).toBe("45 min");
  });
});

describe("tripMinutes", () => {
  const a = { lat: 3.12, lon: 101.65 }, b = { lat: 3.14, lon: 101.69 }, c = { lat: 3.05, lon: 101.7 };
  it("guesses every part while routes load and adds the stays", async () => {
    const { tripMinutes, guessLegMin } = await import("./stops.js");
    expect(tripMinutes([a, b, c], [60], [])).toBe(guessLegMin(a, b) + 60 + guessLegMin(b, c));
  });
  it("uses a part's real length once its routes are back", async () => {
    const { tripMinutes, guessLegMin } = await import("./stops.js");
    expect(tripMinutes([a, b, c], [30], [25, null])).toBe(25 + 30 + guessLegMin(b, c));
    expect(tripMinutes([a, c], [], [40])).toBe(40);
  });
  it("has no length without both ends", async () => {
    const { tripMinutes } = await import("./stops.js");
    expect(tripMinutes([a], [], [])).toBeNull();
  });
});
