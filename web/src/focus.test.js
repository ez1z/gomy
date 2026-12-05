import { describe, expect, it } from "vitest";
import { firstFocusable } from "./focus.js";

describe("firstFocusable", () => {
  const live = { id: "live", isConnected: true, disabled: false };
  it("returns the first mounted, enabled candidate in order", () => {
    const first = { id: "a", isConnected: true, disabled: false };
    expect(firstFocusable([first, live])).toBe(first);
  });
  it("skips a disabled candidate", () => {
    const disabled = { id: "find", isConnected: true, disabled: true };
    expect(firstFocusable([disabled, live])).toBe(live);
  });
  it("skips an unmounted candidate", () => {
    const gone = { id: "gone", isConnected: false, disabled: false };
    expect(firstFocusable([gone, live])).toBe(live);
  });
  it("skips null and undefined entries", () => {
    expect(firstFocusable([null, undefined, live])).toBe(live);
  });
  it("treats an element with no disabled property (a tabIndex heading) as focusable", () => {
    const heading = { id: "h2", isConnected: true };
    expect(firstFocusable([{ isConnected: true, disabled: true }, heading])).toBe(heading);
  });
  it("returns null when nothing can take focus", () => {
    expect(firstFocusable([null, { isConnected: true, disabled: true }])).toBeNull();
    expect(firstFocusable([])).toBeNull();
  });
});
