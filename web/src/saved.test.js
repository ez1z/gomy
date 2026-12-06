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
  it("starts with no home and no campus", () => {
    expect(loadSaved()).toEqual({ home: null, campus: null });
    expect(DEFAULT_SAVED.campus).toBe(null);
  });
  it("saves home and campus under the versioned key", () => {
    setSaved("home", { name: "Bangsar South", lat: 3.11, lon: 101.67 });
    setSaved("campus", { name: "APU", lat: 3.0553, lon: 101.7004 });
    expect(JSON.parse(localStorage.getItem(SAVED_KEY)).home).toEqual({ name: "Home", lat: 3.11, lon: 101.67 });
    expect(loadSaved()).toEqual({
      home: { name: "Home", lat: 3.11, lon: 101.67 },
      campus: { name: "Campus", lat: 3.0553, lon: 101.7004 },
    });
  });
  it("keeps home from the old store but drops the campus everyone was given", () => {
    localStorage.setItem("gomy.places.v1", JSON.stringify({
      home: { name: "Home", lat: 3.11, lon: 101.67 },
      campus: { name: "My campus (UM)", lat: 3.1257602, lon: 101.6558796 },
    }));
    expect(loadSaved()).toEqual({ home: { name: "Home", lat: 3.11, lon: 101.67 }, campus: null });
  });
  it("falls back on corrupt or partial data", () => {
    localStorage.setItem(SAVED_KEY, "{not json");
    expect(loadSaved()).toEqual(DEFAULT_SAVED);
    expect(sanitizeSaved([1, 2])).toEqual(DEFAULT_SAVED);
    expect(sanitizeSaved({ home: { lat: "3", lon: 101 }, campus: { lat: 51.5, lon: 0 } })).toEqual(DEFAULT_SAVED);
    expect(sanitizeSaved({ home: { lat: 3.2, lon: 101.6, name: "x" } }).home).toEqual({ name: "Home", lat: 3.2, lon: 101.6 });
  });
  it("knows when a place is already saved", () => {
    const saved = setSaved("campus", { lat: 3.0553, lon: 101.7004 });
    expect(isSavedPlace(saved, { lat: 3.0553, lon: 101.7004 })).toBe(true);
    expect(isSavedPlace(saved, { lat: 3, lon: 101 })).toBe(false);
  });
});
