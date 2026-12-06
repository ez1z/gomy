import { describe, expect, it } from "vitest";
import {
  REPORT_TYPES, reportType, reportAria, problemCount, relativeTime,
  shareUrl, tripIdFromSearch, buildTripBody, tripState, pickPrefs,
} from "./reports.js";
import { DEFAULT_PREFS } from "./prefs.js";

describe("report types", () => {
  it("has the report labels and symbols", () => {
    expect(REPORT_TYPES.map((t) => [t.value, t.label])).toEqual([
      ["blocked", "Blocked path"],
      ["no_sidewalk", "No sidewalk"],
      ["no_shelter", "No shelter"],
      ["unsafe", "Feels unsafe"],
      ["flooded", "Flooded / pools water"],
      ["narrow_path", "Narrow path"],
      ["uneven_surface", "Uneven surface"],
      ["no_ramp", "Steps / no ramp"],
    ]);
    expect(new Set(REPORT_TYPES.map((t) => t.symbol)).size).toBe(8);
    expect(reportType("flooded").tone).toBe("water");
    expect(["narrow_path", "uneven_surface", "no_ramp"].map((type) => [reportType(type).label, reportType(type).symbol])).toEqual([
      ["Narrow path", "N"], ["Uneven surface", "U"], ["Steps / no ramp", "R"],
    ]);
  });
  it("aria label", () => {
    expect(reportAria({ type: "blocked" })).toBe("Report: Blocked path");
    expect(reportType("zzz").label).toBe("Problem");
  });
});

describe("problemCount", () => {
  it("pluralises and hides when empty", () => {
    expect(problemCount({ reports: [] })).toBe("");
    expect(problemCount({})).toBe("");
    expect(problemCount({ reports: [{}] })).toBe("1 reported problem on this route");
    expect(problemCount({ reports: [{}, {}] })).toBe("2 reported problems on this route");
  });
});

describe("relativeTime", () => {
  const now = Date.parse("2026-12-05T10:00:00Z");
  it("formats ages", () => {
    expect(relativeTime("2026-12-05T09:59:40Z", now)).toBe("just now");
    expect(relativeTime("2026-12-05T09:59:00Z", now)).toBe("1 minute ago");
    expect(relativeTime("2026-12-05T09:15:00Z", now)).toBe("45 minutes ago");
    expect(relativeTime("2026-12-05T09:00:00Z", now)).toBe("1 hour ago");
    expect(relativeTime("2026-12-05T05:00:00Z", now)).toBe("5 hours ago");
    expect(relativeTime("2026-12-03T10:00:00Z", now)).toBe("2 days ago");
  });
  it("handles future and bad input", () => {
    expect(relativeTime("2026-12-05T10:05:00Z", now)).toBe("just now");
    expect(relativeTime("nope", now)).toBe("");
    expect(relativeTime(null, now)).toBe("");
  });
});

describe("share links", () => {
  it("builds the url", () => {
    expect(shareUrl("https://gomy.example", "abc123")).toBe("https://gomy.example/?trip=abc123");
  });
  it("reads the trip id", () => {
    expect(tripIdFromSearch("?trip=abc123")).toBe("abc123");
    expect(tripIdFromSearch("?x=1&trip=q")).toBe("q");
    expect(tripIdFromSearch("")).toBeNull();
    expect(tripIdFromSearch("?trip=")).toBeNull();
  });
  it("sends only the known prefs keys and caps labels", () => {
    const body = buildTripBody(
      { name: "A".repeat(200), lat: 3.1, lon: 101.7 },
      { name: "B", lat: 3.2, lon: 101.6 },
      { ...DEFAULT_PREFS, extra: 1 },
      "Fastest",
    );
    expect(Object.keys(body.preferences).sort()).toEqual(["bus", "ehail", "fewer_changes", "keep_dry", "mobility", "priority", "step_free", "train", "walk"]);
    expect(body.origin_label).toHaveLength(120);
    expect(body).toMatchObject({ olat: 3.1, olon: 101.7, dlat: 3.2, dlon: 101.6, destination_label: "B", option_name: "Fastest" });
  });
  it("restores state from a trip", () => {
    const st = tripState({
      olat: 3.1, olon: 101.7, dlat: 3.2, dlon: 101.6, origin_label: "APU", destination_label: "KLCC",
      preferences: { priority: "budget", walk: "lots", keep_dry: false, mobility: true, train: true, ehail: false, junk: 1 },
      option_name: "Cheapest",
    });
    expect(st.from).toEqual({ name: "APU", lat: 3.1, lon: 101.7 });
    expect(st.to.name).toBe("KLCC");
    expect(st.prefs.priority).toBe("budget");
    expect(st.prefs.junk).toBeUndefined();
    expect(st.optionName).toBe("Cheapest");
    expect(tripState({ olat: 1, olon: 2, dlat: 3, dlon: 4, preferences: null, option_name: "" }).optionName).toBeNull();
  });
  it("pickPrefs falls back to defaults", () => {
    expect(pickPrefs(null)).toEqual(DEFAULT_PREFS);
  });
});
