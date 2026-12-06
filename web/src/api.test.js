import { afterEach, describe, expect, it, vi } from "vitest";
import {
  errorMessage, planQuery, planTrip, searchPlaces,
  createReport, listReports, voteReport, createTrip, getTrip,
  MSG_NETWORK, MSG_SERVER, MSG_SEARCH, MSG_SAME, MSG_REPORT_NETWORK, MSG_PHOTO_BIG, MSG_REPORT_GONE, MSG_TRIP_EXPIRED,
} from "./api.js";
import { DEFAULT_PREFS } from "./prefs.js";

const from = { name: "APU", lat: 3.0557071, lon: 101.7009925 };
const to = { name: "KLCC", lat: 3.1573751, lon: 101.7123797 };

describe("planQuery", () => {
  it("builds the exact params with booleans as true/false", () => {
    const q = new URLSearchParams(planQuery(from, to, DEFAULT_PREFS, false));
    expect(Object.fromEntries(q)).toEqual({
      olat: "3.0557071", olon: "101.7009925", dlat: "3.1573751", dlon: "101.7123797",
      priority: "mix", walk: "some", keep_dry: "true", mobility: "false", step_free: "false",
      train: "true", bus: "true", ehail: "true", fewer_changes: "false", simulate_rain: "false",
    });
  });
  it("passes rain and prefs through", () => {
    const q = new URLSearchParams(
      planQuery(from, to, { ...DEFAULT_PREFS, keep_dry: false, mobility: true, step_free: true, priority: "budget" }, true),
    );
    expect(q.get("simulate_rain")).toBe("true");
    expect(q.get("keep_dry")).toBe("false");
    expect(q.get("mobility")).toBe("true");
    expect(q.get("step_free")).toBe("true");
    expect(q.get("priority")).toBe("budget");
  });
  it("adds depart only when given", () => {
    expect(new URLSearchParams(planQuery(from, to, DEFAULT_PREFS, false)).has("depart")).toBe(false);
    expect(new URLSearchParams(planQuery(from, to, DEFAULT_PREFS, false, null)).has("depart")).toBe(false);
    expect(new URLSearchParams(planQuery(from, to, DEFAULT_PREFS, false, "")).has("depart")).toBe(false);
    const q = new URLSearchParams(planQuery(from, to, DEFAULT_PREFS, true, "2026-12-05T17:30"));
    expect(q.get("depart")).toBe("2026-12-05T17:30");
    expect(q.get("simulate_rain")).toBe("true");
    expect(planQuery(from, to, DEFAULT_PREFS, false, "2026-12-05T17:30")).toContain("depart=2026-12-05T17%3A30");
  });
});

describe("errorMessage", () => {
  it("maps statuses", () => {
    expect(errorMessage("plan", 500)).toBe(MSG_SERVER);
    expect(errorMessage("plan", 503)).toBe(MSG_SERVER);
    expect(errorMessage("search", 502)).toBe(MSG_SEARCH);
    expect(errorMessage("plan", 422, MSG_SAME)).toBe(MSG_SAME);
    expect(errorMessage("plan", 422, [{ msg: "x" }])).toBe(MSG_SERVER);
  });
});

describe("fetch wrappers", () => {
  afterEach(() => vi.unstubAllGlobals());
  const reply = (status, body) =>
    vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body });

  it("maps a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("failed")));
    await expect(planTrip(from, to, DEFAULT_PREFS)).rejects.toThrow(MSG_NETWORK);
    await expect(searchPlaces("apu")).rejects.toThrow(MSG_SEARCH);
  });
  it("maps search 502 and plan 500/422", async () => {
    vi.stubGlobal("fetch", reply(502, {}));
    await expect(searchPlaces("apu")).rejects.toThrow(MSG_SEARCH);
    vi.stubGlobal("fetch", reply(500, {}));
    await expect(planTrip(from, to, DEFAULT_PREFS)).rejects.toThrow(MSG_SERVER);
    vi.stubGlobal("fetch", reply(422, { detail: MSG_SAME }));
    await expect(planTrip(from, to, DEFAULT_PREFS)).rejects.toThrow(MSG_SAME);
  });
  it("sends depart and shows the server's 422 text for a bad time", async () => {
    const past = "That time has passed. Pick a later time.";
    const f = reply(422, { detail: past });
    vi.stubGlobal("fetch", f);
    await expect(planTrip(from, to, DEFAULT_PREFS, false, undefined, "2026-12-05T08:00")).rejects.toThrow(past);
    expect(f.mock.calls[0][0]).toContain("depart=2026-12-05T08%3A00");
    const ok = reply(200, { options: [] });
    vi.stubGlobal("fetch", ok);
    await planTrip(from, to, DEFAULT_PREFS, false);
    expect(ok.mock.calls[0][0]).not.toContain("depart=");
  });
  it("returns json and encodes the search query", async () => {
    const f = reply(200, [{ name: "A" }]);
    vi.stubGlobal("fetch", f);
    expect(await searchPlaces("kl sentral")).toEqual([{ name: "A" }]);
    expect(f.mock.calls[0][0]).toBe("/api/search?q=kl%20sentral");
  });
});

describe("plan timeout", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
  const hang = () =>
    vi.fn((url, init) => new Promise((_, rej) => {
      init.signal.addEventListener("abort", () => rej(new DOMException("aborted", "AbortError")));
    }));

  it("shows the server message after 45 s", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", hang());
    const p = planTrip(from, to, DEFAULT_PREFS, false, new AbortController().signal);
    const check = expect(p).rejects.toThrow(MSG_SERVER);
    await vi.advanceTimersByTimeAsync(45000);
    await check;
  });
  it("still swallows a user abort as AbortError", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", hang());
    const ctrl = new AbortController();
    const p = planTrip(from, to, DEFAULT_PREFS, false, ctrl.signal);
    const check = expect(p).rejects.toMatchObject({ name: "AbortError" });
    ctrl.abort();
    await check;
  });
  it("works without AbortSignal.any", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", hang());
    const orig = AbortSignal.any;
    AbortSignal.any = undefined;
    try {
      const ctrl = new AbortController();
      const p = planTrip(from, to, DEFAULT_PREFS, false, ctrl.signal);
      const check = expect(p).rejects.toMatchObject({ name: "AbortError" });
      ctrl.abort();
      await check;
      const p2 = planTrip(from, to, DEFAULT_PREFS, false, new AbortController().signal);
      const check2 = expect(p2).rejects.toThrow(MSG_SERVER);
      await vi.advanceTimersByTimeAsync(45000);
      await check2;
    } finally {
      AbortSignal.any = orig;
    }
  });
});

describe("report and trip calls", () => {
  afterEach(() => vi.unstubAllGlobals());
  const reply = (status, body) =>
    vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body });
  const args = { type: "blocked", lat: 3.1, lon: 101.7, note: "n", deviceId: "d", photo: null };

  it("createReport sends FormData without a manual Content-Type", async () => {
    const f = reply(201, { id: 1 });
    vi.stubGlobal("fetch", f);
    await createReport({ ...args, photo: new Blob(["x"], { type: "image/png" }) });
    const [url, init] = f.mock.calls[0];
    expect(url).toBe("/api/reports");
    expect(init.method).toBe("POST");
    expect(init.headers).toBeUndefined();
    expect(init.body.get("type")).toBe("blocked");
    expect(init.body.get("device_id")).toBe("d");
    expect(init.body.get("photo")).toBeTruthy();
  });
  it("createReport omits an absent photo and empty note", async () => {
    const f = reply(201, {});
    vi.stubGlobal("fetch", f);
    await createReport({ ...args, note: "" });
    expect(f.mock.calls[0][1].body.has("photo")).toBe(false);
    expect(f.mock.calls[0][1].body.has("note")).toBe(false);
  });
  it("createReport maps network, 429, 413, 422", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("x")));
    await expect(createReport(args)).rejects.toThrow(MSG_REPORT_NETWORK);
    vi.stubGlobal("fetch", reply(429, { detail: "Too many reports. Try again later." }));
    await expect(createReport(args)).rejects.toThrow("Too many reports. Try again later.");
    vi.stubGlobal("fetch", reply(413, {}));
    await expect(createReport(args)).rejects.toThrow(MSG_PHOTO_BIG);
    vi.stubGlobal("fetch", reply(422, { detail: "Bad spot" }));
    await expect(createReport(args)).rejects.toThrow("Bad spot");
  });
  it("listReports builds the bbox", async () => {
    const f = reply(200, []);
    vi.stubGlobal("fetch", f);
    await listReports({ minLon: 101.5, minLat: 3, maxLon: 101.8, maxLat: 3.2 });
    expect(f.mock.calls[0][0]).toBe("/api/reports?bbox=101.50000,3.00000,101.80000,3.20000");
  });
  it("voteReport posts JSON and maps 404 and 429", async () => {
    const f = reply(200, { id: 5 });
    vi.stubGlobal("fetch", f);
    await voteReport(5, "d", true);
    expect(f.mock.calls[0][0]).toBe("/api/reports/5/votes");
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ device_id: "d", still_there: true });
    vi.stubGlobal("fetch", reply(404, { detail: "x" }));
    await expect(voteReport(5, "d", false)).rejects.toThrow(MSG_REPORT_GONE);
    vi.stubGlobal("fetch", reply(429, { detail: "Too many votes. Try again later." }));
    await expect(voteReport(5, "d", false)).rejects.toThrow("Too many votes. Try again later.");
  });
  it("trips: create, get, expired, rate limited", async () => {
    const f = reply(201, { id: "abc" });
    vi.stubGlobal("fetch", f);
    expect(await createTrip({ olat: 1 })).toEqual({ id: "abc" });
    expect(f.mock.calls[0][0]).toBe("/api/trips");
    vi.stubGlobal("fetch", reply(404, { detail: "nope" }));
    await expect(getTrip("abc")).rejects.toThrow(MSG_TRIP_EXPIRED);
    vi.stubGlobal("fetch", reply(429, { detail: "Too many shared trips. Try again later." }));
    await expect(createTrip({})).rejects.toThrow("Too many shared trips. Try again later.");
  });
});

import { slimOption } from "./api.js";
import { test as t2, expect as e2 } from "vitest";
t2("slimOption drops map paths but keeps steps", () => {
  const o = slimOption({ name: "Bus", minutes: 9, cost: [1, 2], walk_km: 0.3, open_km: 0.1, arrive: "x",
    legs: [{ mode: "bus", route: "T789", path: [[1, 2]], segments: [{ line: "T789", path: [[1, 2]], from: "A", to: "B" }] }] });
  e2(o.legs[0]).toEqual({ mode: "bus", route: "T789", segments: [{ line: "T789", from: "A", to: "B" }] });
  e2(slimOption(null)).toBe(null);
});
