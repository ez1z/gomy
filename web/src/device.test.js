import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getDeviceId, DEVICE_KEY, _resetDeviceCache } from "./device.js";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

function stubStorage(initial = {}, broken = false) {
  const data = { ...initial };
  vi.stubGlobal("localStorage", {
    getItem: (k) => {
      if (broken) throw new Error("denied");
      return k in data ? data[k] : null;
    },
    setItem: (k, v) => {
      if (broken) throw new Error("denied");
      data[k] = String(v);
    },
  });
  return data;
}

describe("getDeviceId", () => {
  beforeEach(() => _resetDeviceCache());
  afterEach(() => vi.unstubAllGlobals());

  it("creates a uuid and persists it", () => {
    const data = stubStorage();
    const id = getDeviceId();
    expect(id).toMatch(UUID);
    expect(data[DEVICE_KEY]).toBe(id);
  });
  it("returns the saved id", () => {
    const saved = "11111111-2222-4333-8444-555555555555";
    stubStorage({ [DEVICE_KEY]: saved });
    expect(getDeviceId()).toBe(saved);
  });
  it("replaces a corrupt saved value", () => {
    const data = stubStorage({ [DEVICE_KEY]: "not-a-uuid" });
    const id = getDeviceId();
    expect(id).toMatch(UUID);
    expect(data[DEVICE_KEY]).toBe(id);
  });
  it("falls back without randomUUID", () => {
    stubStorage();
    vi.stubGlobal("crypto", { getRandomValues: (a) => a.fill(7) });
    expect(getDeviceId()).toMatch(UUID);
  });
  it("is stable for the visit when storage is unavailable", () => {
    stubStorage({}, true);
    const a = getDeviceId();
    expect(a).toMatch(UUID);
    expect(getDeviceId()).toBe(a);
  });
});
