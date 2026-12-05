import { beforeEach, describe, expect, it } from "vitest";
import { DEFAULT_SAVED, SAVED_KEY, isSavedPlace, loadSaved, sanitizeSaved, setSaved } from "./saved.js";

beforeEach(() => {
  const data = new Map();
  globalThis.localStorage = {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => void data.set(k, String(v)),
    removeItem: (k) => void data.delete(k),
    clear: () => data.clear(),
  };
});

describe("saved places", () => {
  it("defaults to campus and no home", () => {
    expect(loadSaved()).toEqual(DEFAULT_SAVED);
    expect(DEFAULT_SAVED.campus.name).toBe("My campus (UM)");
  });
  it("saves and loads home under the versioned key", () => {
    setSaved("home", { name: "Bangsar South", lat: 3.11, lon: 101.67 });
    expect(JSON.parse(localStorage.getItem(SAVED_KEY)).home).toEqual({ name: "Home", lat: 3.11, lon: 101.67 });
    expect(loadSaved().home).toEqual({ name: "Home", lat: 3.11, lon: 101.67 });
    expect(loadSaved().campus).toEqual(DEFAULT_SAVED.campus);
  });
  it("falls back on corrupt or partial data", () => {
    localStorage.setItem(SAVED_KEY, "{not json");
    expect(loadSaved()).toEqual(DEFAULT_SAVED);
    expect(sanitizeSaved([1, 2])).toEqual(DEFAULT_SAVED);
    expect(sanitizeSaved({ home: { lat: "3", lon: 101 }, campus: { lat: 51.5, lon: 0 } })).toEqual(DEFAULT_SAVED);
    expect(sanitizeSaved({ home: { lat: 3.2, lon: 101.6, name: "x" } }).home).toEqual({ name: "Home", lat: 3.2, lon: 101.6 });
  });
  it("knows when a place is already saved", () => {
    expect(isSavedPlace(DEFAULT_SAVED, { lat: DEFAULT_SAVED.campus.lat, lon: DEFAULT_SAVED.campus.lon })).toBe(true);
    expect(isSavedPlace(DEFAULT_SAVED, { lat: 3, lon: 101 })).toBe(false);
  });
});
