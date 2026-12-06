import json

import pytest

import assistant

BUS_TRAIN = {
    "name": "Bus T789 + Train + Walk",
    "minutes": 49,
    "cost": [3.2, 5.2],
    "walk_km": 1.25,
    "open_km": 1.04,
    "arrive": "2026-12-07T08:41:00+08:00",
    "legs": [
        {"mode": "walk", "min": 12, "km": 0.91, "start": "2026-12-07T07:52:00+08:00"},
        {"mode": "bus", "min": 6, "route": "T789", "from_station": "DEWAN TUNKU CANSELOR UM",
         "to_station": "FLAT PKNS KERINCHI", "board_at": "2026-12-07T08:06:33+08:00", "fare_estimated": True},
        {"mode": "walk", "min": 4, "km": 0.29},
        {"mode": "train", "min": 26, "from_station": "UNIVERSITI", "to_station": "BUKIT BINTANG",
         "segments": [{"line": "Kelana Jaya Line"}, {"line": "Kajang Line"}]},
        {"mode": "walk", "min": 1, "km": 0.05},
    ],
}
GRAB = {"name": "Grab/Bolt", "minutes": 21, "cost": [17, 29], "walk_km": 0, "open_km": 0,
        "legs": [{"mode": "ehail", "min": 21, "start": "2026-12-07T13:00:00+08:00"}]}


@pytest.fixture(autouse=True)
def no_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assistant._cache.clear()
    assistant._hits.clear()
    assistant._state.update(down_until=0.0, last_error=None, last_ok=None, model=0, simple=0)


def body(option, **extra):
    return {"option": option, "origin_label": "UM", "destination_label": "Bukit Bintang",
            "weather": {"raining": False}, "preferences": {"walk": "some"}, **extra}


def test_context_counts_changes_and_reads_times():
    ctx = assistant.context(body(BUS_TRAIN))
    assert ctx["changes"] == 2  # bus, then two train lines
    assert ctx["start"].hour == 7 and ctx["arrive"].hour == 8
    assert ctx["has_bus"] and ctx["has_train"] and not ctx["has_ehail"]
    assert "Bus T789" in ctx["steps"][1] and "8:06 AM" in ctx["steps"][1]


def test_rule_tips_fit_the_trip():
    out = assistant.advise(body(BUS_TRAIN))
    assert out["source"] == "tips"
    text = " ".join(out["dos"] + out["donts"])
    assert "Touch 'n Go" in text and "Tap in and out" in text
    assert "rush hour" in text  # Monday 7:52 AM
    assert "umbrella" not in text
    assert out["summary"].startswith("Leave at 7:52 AM")


def test_rain_adds_umbrella_and_grab_warning():
    out = assistant.advise(body(BUS_TRAIN, weather={"raining": True}))
    assert any("umbrella" in t for t in out["dos"])
    out = assistant.advise(body(GRAB, weather={"level": "storm"}))
    assert any("Grab" in t for t in out["donts"])
    assert any("plate number" in t for t in out["dos"])


def test_rule_answer_without_ai():
    out = assistant.advise(body(GRAB, question="How much will it cost?"))
    assert out == {"source": "tips", "answer": "Expect about RM17 to RM29 for Grab/Bolt. Prices are estimates."}


def gemini_reply(payload):
    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]}).encode()

    return Resp()


def test_uses_gemini_when_key_set(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    seen = []

    def fake(req, timeout):
        seen.append(json.loads(req.data))
        assert req.get_header("X-goog-api-key") == "k"
        return gemini_reply({"summary": "Go now.", "dos": ["Bring water"], "donts": ["Don't run"]})

    monkeypatch.setattr(assistant.urllib.request, "urlopen", fake)
    out = assistant.advise(body(BUS_TRAIN))
    assert out == {"source": "ai", "summary": "Go now.", "dos": ["Bring water"], "donts": ["Don't run"]}
    assert "Bus T789" in seen[0]["contents"][0]["parts"][0]["text"]
    assistant.advise(body(BUS_TRAIN))
    assert len(seen) == 1  # second time comes from the cache


def test_falls_back_when_gemini_fails(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")

    def boom(req, timeout):
        raise assistant.urllib.error.HTTPError(req.full_url, 429, "quota", {}, None)

    monkeypatch.setattr(assistant.urllib.request, "urlopen", boom)
    out = assistant.advise(body(BUS_TRAIN))
    assert out["source"] == "tips" and out["dos"]
    assert assistant._state["down_until"] > 0
    out = assistant.advise(body(BUS_TRAIN, question="Is it raining?"))
    assert out["source"] == "tips"


def test_falls_back_on_bad_json(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(assistant.urllib.request, "urlopen", lambda req, timeout: gemini_reply({"oops": 1}))
    assert assistant.advise(body(GRAB))["source"] == "tips"


def test_answer_from_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(assistant.urllib.request, "urlopen",
                        lambda req, timeout: gemini_reply({"answer": "Use exit B."}))
    out = assistant.advise(body(BUS_TRAIN, question="Which exit?", history=[{"q": "hi", "a": "hello"}]))
    assert out == {"source": "ai", "answer": "Use exit B."}


def test_rate_limit_per_ip(monkeypatch):
    monkeypatch.setattr(assistant, "AI_PER_IP_PER_HOUR", 2)
    assert assistant._allow("a") and assistant._allow("a")
    assert not assistant._allow("a")
    assert assistant._allow("b")


def test_assist_endpoint(client):
    r = client.post("/api/assist", json=body(GRAB))
    assert r.status_code == 200 and r.json()["source"] == "tips"
    r = client.post("/api/assist", json={"option": {"legs": [{"path": [[1, 2]] * 5000}]}})
    assert r.status_code == 413
    r = client.post("/api/assist", json={"question": "x"})
    assert r.status_code == 422


def test_rule_answers_for_the_suggested_questions():
    ask = lambda o, q: assistant.advise(body(o, question=q))["answer"]
    assert "Touch 'n Go" in ask(BUS_TRAIN, "What should I bring?")
    assert "15 to 30 minutes" in ask(BUS_TRAIN, "What if I miss it?")
    assert "plate" in ask(GRAB, "Is it safe at night?")
    assert ask(GRAB, "Tell me a joke").startswith("Here is the route: Grab or Bolt ride")


def test_status_shows_googles_error_without_the_key(monkeypatch):
    import io
    secret = "AIza-secret-123"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    payload = json.dumps({"error": {"status": "NOT_FOUND",
                                    "message": f"models/x is not found (key {secret})"}}).encode()

    def missing(req, timeout):
        raise assistant.urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(payload))

    monkeypatch.setattr(assistant.urllib.request, "urlopen", missing)
    assert assistant.advise(body(GRAB))["source"] == "tips"
    status = assistant.ai_status()
    assert status["enabled"] and status["model"] == assistant.MODELS[-1]
    err = status["last_error"]["error"]
    assert err.startswith("HTTP 404: NOT_FOUND") and secret not in err and "[key]" in err
    assert not status["cooling_down"]


def test_status_records_success(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(assistant.urllib.request, "urlopen",
                        lambda req, timeout: gemini_reply({"answer": "Bring an umbrella."}))
    assert assistant.advise(body(GRAB, question="Rain?"))["source"] == "ai"
    status = assistant.ai_status()
    assert status["last_ok_ago_s"] == 0 and status["last_error"] is None


def _http_error(req, code, status, message):
    import io
    payload = json.dumps({"error": {"status": status, "message": message}}).encode()
    return assistant.urllib.error.HTTPError(req.full_url, code, status, {}, io.BytesIO(payload))


def test_retired_model_moves_to_the_next(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    seen = []

    def fake(req, timeout):
        seen.append(req.full_url)
        if assistant.MODELS[0] in req.full_url:
            raise _http_error(req, 404, "NOT_FOUND", "model is no longer available")
        return gemini_reply({"answer": "Bring an umbrella."})

    monkeypatch.setattr(assistant.urllib.request, "urlopen", fake)
    assert assistant.advise(body(GRAB, question="Rain?"))["source"] == "ai"
    assert assistant.MODELS[1] in seen[-1] and assistant.ai_status()["model"] == assistant.MODELS[1]
    seen.clear()
    assistant.advise(body(GRAB, question="Bring?"))
    assert len(seen) == 1 and assistant.MODELS[1] in seen[0]  # remembers the working model


def test_simpler_request_after_400(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    bodies = []

    def fake(req, timeout):
        sent = json.loads(req.data)
        bodies.append(sent["generationConfig"])
        if "responseSchema" in sent["generationConfig"]:
            raise _http_error(req, 400, "INVALID_ARGUMENT", "Request contains an invalid argument.")
        return gemini_reply({"answer": "Fine."})

    monkeypatch.setattr(assistant.urllib.request, "urlopen", fake)
    assert assistant.advise(body(GRAB, question="Rain?"))["source"] == "ai"
    assert "thinkingConfig" not in bodies[1] and "responseSchema" not in bodies[2]
    assert bodies[2]["responseMimeType"] == "application/json"
    assert assistant.ai_status()["simpler_request_step"] == 2


def test_reads_json_wrapped_in_a_code_fence():
    assert assistant._parse('```json\n{"answer": "Hi"}\n```') == {"answer": "Hi"}
    assert assistant._parse('Sure! {"answer": "Hi"}') == {"answer": "Hi"}


def test_drops_thinking_budget_when_refused(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    bodies = []

    def fake(req, timeout):
        sent = json.loads(req.data)
        bodies.append(sent)
        if "thinkingConfig" in sent["generationConfig"]:
            raise _http_error(req, 400, "INVALID_ARGUMENT", "Thinking budget is not supported")
        return gemini_reply({"answer": "Fine."})

    monkeypatch.setattr(assistant.urllib.request, "urlopen", fake)
    assert assistant.advise(body(GRAB, question="Rain?"))["source"] == "ai"
    assert len(bodies) == 2 and "thinkingConfig" not in bodies[1]["generationConfig"]


def test_answer_prompt_lists_the_other_ways(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    seen = []

    def fake(req, timeout):
        seen.append(json.loads(req.data))
        return gemini_reply({"answer": "The bus and train is cheaper."})

    monkeypatch.setattr(assistant.urllib.request, "urlopen", fake)
    out = assistant.advise(body(GRAB, question="Is there a cheaper way?", others=[BUS_TRAIN, "junk"]))
    assert out["source"] == "ai"
    prompt = seen[0]["contents"][0]["parts"][0]["text"]
    assert "Other ways Gomy found" in prompt and "Bus T789 from DEWAN TUNKU CANSELOR UM" in prompt
    assert "Never suggest a route" in seen[0]["systemInstruction"]["parts"][0]["text"]

