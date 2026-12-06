import { beforeEach, describe, expect, it } from "vitest";
import { DEFAULT_PREFS, loadPrefs, savePrefs, priorityLabel, PREFS_KEY } from "./prefs.js";

function installStorage() {
  const data = new Map();
  globalThis.localStorage = {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => void data.set(k, String(v)),
    removeItem: (k) => void data.delete(k),
    clear: () => data.clear(),
  };
}

describe("prefs", () => {
  beforeEach(installStorage);

  it("has the documented defaults", () => {
    expect(DEFAULT_PREFS).toEqual({
      priority: "mix", walk: "some", keep_dry: true, mobility: false, step_free: false, train: true, bus: true, ehail: true, fewer_changes: false,
    });
  });

  it("returns null when nothing is saved", () => {
    expect(loadPrefs()).toBeNull();
  });

  it("round-trips saved prefs including step-free access", () => {
    const p = { ...DEFAULT_PREFS, priority: "budget", walk: "little", train: false, step_free: true };
    savePrefs(p);
    expect(localStorage.getItem("gomy.prefs.v1")).not.toBeNull();
    expect(loadPrefs()).toEqual(p);
    savePrefs({ ...p, step_free: false });
    expect(loadPrefs().step_free).toBe(false);
  });

  it("returns null for corrupt data", () => {
    localStorage.setItem(PREFS_KEY, "{not json");
    expect(loadPrefs()).toBeNull();
    localStorage.setItem(PREFS_KEY, "42");
    expect(loadPrefs()).toBeNull();
    localStorage.setItem(PREFS_KEY, "null");
    expect(loadPrefs()).toBeNull();
  });

  it("merges defaults into partial data, including step-free access", () => {
    localStorage.setItem(PREFS_KEY, JSON.stringify({ priority: "fastest" }));
    expect(loadPrefs()).toEqual({ ...DEFAULT_PREFS, priority: "fastest", step_free: false });
  });

  it("defaults step_free when its saved value is corrupt", () => {
    localStorage.setItem(PREFS_KEY, JSON.stringify({ step_free: "yes" }));
    expect(loadPrefs()).toEqual(DEFAULT_PREFS);
  });

  it("falls back per key for invalid enum values", () => {
    localStorage.setItem(PREFS_KEY, JSON.stringify({ priority: "x", walk: "huge", train: false }));
    expect(loadPrefs()).toEqual({ ...DEFAULT_PREFS, train: false });
  });

  it("falls back per key for wrong types", () => {
    localStorage.setItem(
      PREFS_KEY,
      JSON.stringify({ keep_dry: "yes", mobility: 1, train: null, ehail: false, priority: 5 })
    );
    expect(loadPrefs()).toEqual({ ...DEFAULT_PREFS, ehail: false });
  });

  it("drops unknown extra keys", () => {
    localStorage.setItem(PREFS_KEY, JSON.stringify({ walk: "lots", extra: 1 }));
    const p = loadPrefs();
    expect(p).toEqual({ ...DEFAULT_PREFS, walk: "lots" });
    expect("extra" in p).toBe(false);
  });

  it("labels priorities", () => {
    expect(priorityLabel("budget")).toBe("Save money");
    expect(priorityLabel("fastest")).toBe("Get there fast");
    expect(priorityLabel("mix")).toBe("A mix");
    expect(priorityLabel("zzz")).toBe("A mix");
  });
});
