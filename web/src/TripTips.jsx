import { useEffect, useId, useState } from "react";
import { slimOption, tripTips } from "./api.js";

const SPARK = (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z" />
    <path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z" />
  </svg>
);

const SUGGESTED = ["What if I miss it?", "Is it safe at night?", "What should I bring?"];

// A short plan with do's and don'ts for the chosen route, and a box to ask follow-ups.
// The server uses Gemini when it can and built-in tips when it can't.
export default function TripTips({ option, others = [], from, to, weather, prefs }) {
  const [tips, setTips] = useState({ status: "idle", data: null });
  const [chat, setChat] = useState([]);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const inputId = useId();

  const base = option
    ? {
        option: slimOption(option),
        origin_label: (from?.name ?? "").slice(0, 120),
        destination_label: (to?.name ?? "").slice(0, 120),
        weather: weather ? { raining: !!weather.raining, level: weather.level, summary: weather.summary } : {},
        preferences: prefs ? { walk: prefs.walk, mobility: !!prefs.mobility, priority: prefs.priority } : {},
      }
    : null;
  const key = base ? JSON.stringify(base) : "";

  useEffect(() => {
    setChat([]);
    if (!key) return undefined;
    const ctrl = new AbortController();
    const timer = setTimeout(() => {
      setTips({ status: "loading", data: null });
      tripTips(JSON.parse(key), ctrl.signal)
        .then((data) => setTips({ status: "done", data }))
        .catch((e) => {
          if (e?.name !== "AbortError") setTips({ status: "error", data: null });
        });
    }, 350);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [key]);

  async function ask(q) {
    const text = q.trim();
    if (!text || asking || !base) return;
    setAsking(true);
    setQuestion("");
    const history = chat.filter((c) => c.a).slice(-6).map((c) => ({ q: c.q, a: c.a }));
    setChat((c) => [...c, { q: text, a: null }]);
    try {
      const rest = others.slice(0, 6).map(slimOption).filter(Boolean);
      const out = await tripTips({ ...base, question: text, history, others: rest });
      setChat((c) => c.map((m, i) => (i === c.length - 1 ? { ...m, a: out.answer, source: out.source } : m)));
    } catch {
      setChat((c) => c.map((m, i) => (i === c.length - 1 ? { ...m, a: "I couldn't answer that just now. Try again." } : m)));
    } finally {
      setAsking(false);
    }
  }

  if (!option || tips.status === "idle" || tips.status === "error") return null;
  const d = tips.data;

  return (
    <section className="tips-card" aria-label="Trip tips" aria-busy={tips.status === "loading"}>
      <div className="tips-head">
        <span className="tips-icon">{SPARK}</span>
        <h3 className="tips-title">Trip tips</h3>
        {d && <span className="tips-source">{d.source === "ai" ? "Gomy AI" : "Built-in tips"}</span>}
      </div>
      {tips.status === "loading" && <p className="tips-loading">Reading your route…</p>}
      {d && (
        <>
          <p className="tips-summary">{d.summary}</p>
          <div className="tips-lists">
            {d.dos?.length > 0 && (
              <div>
                <p className="tips-label tips-label-do">Do</p>
                <ul className="tips-list tips-do">{d.dos.map((t, i) => <li key={i}>{t}</li>)}</ul>
              </div>
            )}
            {d.donts?.length > 0 && (
              <div>
                <p className="tips-label tips-label-dont">Don't</p>
                <ul className="tips-list tips-dont">{d.donts.map((t, i) => <li key={i}>{t}</li>)}</ul>
              </div>
            )}
          </div>

          <div className="tips-chat" aria-live="polite">
            {chat.map((m, i) => (
              <div key={i} className="tips-turn">
                <p className="tips-q">{m.q}</p>
                <p className="tips-a">{m.a ?? "Thinking…"}</p>
              </div>
            ))}
          </div>
          {chat.length === 0 && (
            <div className="tips-suggest">
              {SUGGESTED.map((s) => (
                <button key={s} type="button" className="chip" onClick={() => ask(s)} disabled={asking}>{s}</button>
              ))}
            </div>
          )}
          <form className="tips-ask" onSubmit={(e) => { e.preventDefault(); ask(question); }}>
            <label htmlFor={inputId} className="visually-hidden">Ask Gomy about this trip</label>
            <input
              id={inputId}
              className="field-input tips-input"
              placeholder="Ask Gomy about this trip"
              maxLength={300}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
            />
            <button type="submit" className="tips-send" disabled={asking || !question.trim()}>Ask</button>
          </form>
        </>
      )}
    </section>
  );
}
