import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import Preferences from "./Preferences.jsx";
import PlaceField from "./PlaceField.jsx";
import RainCard from "./RainCard.jsx";

const H0 = Math.floor(Date.now() / 3600000) * 3600;
const rows = [0, 20, 70, 90, 40, 10, 0, 0, 0, 0].map((p, i) => ({ t: H0 + i * 3600, prob: p, precip: p >= 60 ? 1 : 0, code: p >= 90 ? 95 : 1, feels: 30 }));
const iso = (t) => new Date((t + 8 * 3600) * 1000).toISOString().slice(0, 19) + "+08:00";

describe("screens render", () => {
  it("shows one preference question at a time", () => {
    const html = renderToString(<Preferences onSave={() => {}} />);
    expect(html).toContain("What matters most on a trip?");
    expect(html).not.toContain("How far are you happy to walk?");
    expect(html).toContain("Skip");
  });
  it("renders a place step", () => {
    const html = renderToString(<PlaceField label="From" question="Where are you starting?" value={null} onChange={() => {}} showLocation />);
    expect(html).toContain("Where are you starting?");
    expect(html).toContain("My location");
  });
  it("renders the rain card with a ribbon", () => {
    const html = renderToString(<RainCard rows={rows} depart={iso(H0 + 2 * 3600)} arrive={iso(H0 + 2 * 3600 + 1800)} onLeaveAt={() => {}} />);
    expect(html).toContain("rc-ribbon");
    expect(html).toMatch(/Rain likely|Storm/);
  });
  it("renders nothing without data", () => {
    expect(renderToString(<RainCard rows={[]} depart={iso(H0)} />)).toBe("");
  });
});
