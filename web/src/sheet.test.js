import { describe, expect, it } from "vitest";
import { PEEK_PX, sheetHeights, snapSheet, tapSheet } from "./sheet.js";

describe("bottom sheet", () => {
  const h = sheetHeights(800, 480);
  it("has three resting heights", () => {
    expect(h).toEqual({ peek: PEEK_PX, mid: 480, full: 716 });
  });
  it("snaps to the nearest height on a slow release", () => {
    expect(snapSheet(100, h, 0, "mid")).toBe("peek");
    expect(snapSheet(500, h, 0, "peek")).toBe("mid");
    expect(snapSheet(690, h, 0, "mid")).toBe("full");
  });
  it("a flick moves one step from where the drag began", () => {
    expect(snapSheet(470, h, 1.2, "mid")).toBe("peek");
    expect(snapSheet(490, h, -1.2, "mid")).toBe("full");
    expect(snapSheet(80, h, 1.2, "peek")).toBe("peek");
  });
  it("a long flick goes as far as the sheet was dragged", () => {
    expect(snapSheet(716, h, -1.2, "peek")).toBe("full");
    expect(snapSheet(300, h, -1.2, "peek")).toBe("mid");
    expect(snapSheet(76, h, 1.2, "full")).toBe("peek");
    expect(snapSheet(600, h, 1.2, "full")).toBe("mid");
  });
  it("a tap lowers it from the middle and brings it back", () => {
    expect(tapSheet("mid")).toBe("peek");
    expect(tapSheet("peek")).toBe("mid");
    expect(tapSheet("full")).toBe("mid");
  });
  it("keeps the middle height between the others on short screens", () => {
    const s = sheetHeights(500, 900);
    expect(s.mid).toBeLessThan(s.full);
  });
});
