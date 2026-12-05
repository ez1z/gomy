from datetime import datetime

import engine
from engine import (
    EHAIL_WAIT_MIN,
    _badges,
    _option_name,
    _why,
    ehail_rm,
    plan,
    score,
)

KL_SENTRAL = (3.1341106, 101.6865153)
PAVILION = (3.1491540, 101.7129531)
DAY = datetime(2026, 12, 5, 14, 0)
BASE = {"priority": "mix", "walk": "some", "keep_dry": True, "mobility": False,
        "train": True, "ehail": True, "simulate_rain": False, "now": DAY}


class FakeServices:
    def __init__(self, route_ok=True, rain=False, cover=0.0):
        self.route_ok, self.rain, self.cover = route_ok, rain, cover
        self.route_calls = []

    def route(self, profile, a, b):
        self.route_calls.append((profile, a, b))
        if not self.route_ok:
            return None
        km = engine.haversine_km(a, b) * 1.2
        kmh = 4.8 if profile == "foot" else 30
        return {"km": round(km, 2), "min": km / kmh * 60,
                "path": [list(a), [a[0], b[1]], list(b)], "routed": True}

    def rain_now(self, lat, lon):
        return self.rain

    def measure_cover(self, path):
        km = engine.path_length_km(path) * self.cover
        return km, ([list(path)] if self.cover else [])


def prefs(**kw):
    return {**BASE, **kw}


def run(p=None, svc=None, o=KL_SENTRAL, d=PAVILION):
    svc = svc or FakeServices()
    return plan(o[0], o[1], d[0], d[1], p or prefs(), services=svc), svc


def opt(minutes, cost, walk_km=0.0, open_km=None, name="X"):
    return {"name": name, "minutes": minutes, "cost": cost, "walk_km": walk_km,
            "open_km": walk_km if open_km is None else open_km, "badges": []}


# ---- pure functions ----
def test_ehail_rm_formula():
    assert ehail_rm(1, 3) == [6, 10]
    low = round(2.5 + 10 + 4)
    assert ehail_rm(10, 20) == [low, round(low * 1.7)]


def test_score_priority_ordering():
    cheap_slow = opt(30, [2, 2])
    fast_dear = opt(15, [20, 20])
    assert score(cheap_slow, "budget", False) < score(fast_dear, "budget", False)
    assert score(fast_dear, "fastest", False) < score(cheap_slow, "fastest", False)
    assert score(cheap_slow, "mix", False) == 30 + 2.0 * 2


def test_rain_penalty_only_when_wet():
    o = opt(10, [0, 0], walk_km=1.0, open_km=0.8)
    assert score(o, "mix", False) == 10
    assert score(o, "mix", True) == 10 + 15 * 0.8


def test_badges_and_ties():
    a, b = opt(10, [5, 5], 1.0), opt(10, [8, 8], 0.2)
    _badges([a, b])
    assert a["badges"] == ["Fastest", "Cheapest"]
    assert b["badges"] == ["Fastest", "Least walking"]
    only = opt(5, [0, 0], 0)
    _badges([only])
    assert only["badges"] == ["Fastest", "Cheapest", "Least walking"]


def test_why_exact_format():
    top = opt(25, [6, 8], 0.5, name="Train + Walk")          # mean 7
    other = opt(20, [14, 18], 0.0, name="Grab/Bolt")         # mean 16
    assert _why([top, other]) == "RM9 cheaper, 5 min slower, 0.5 km more walking than Grab/Bolt"
    top2 = opt(25, [6, 8], 0.1, name="Train + Walk")
    assert _why([top2, other]) == "RM9 cheaper, 5 min slower than Grab/Bolt"


def test_why_target_is_cheapest_when_top_is_fastest_and_none_cases():
    top = opt(10, [10, 10], 0.0, name="A")
    b = opt(20, [4, 4], 0.0, name="B")
    c = opt(15, [8, 8], 0.0, name="C")
    assert _why([top, b, c]) == "RM6 more, 10 min faster than B"
    assert _why([top]) is None
    assert _why([opt(10, [5, 5], 0.0), opt(10, [5.2, 5.2], 0.1, name="Z")]) is None


def test_names():
    w, e, t = {"mode": "walk"}, {"mode": "ehail"}, {"mode": "train"}
    assert _option_name([w, t, w]) == "Train + Walk"
    assert _option_name([e, t, w]) == "Grab/Bolt + Train + Walk"
    assert _option_name([w]) == "Walk"
    assert _option_name([e]) == "Grab/Bolt"
    assert _option_name([e, t, e]) == "Grab/Bolt + Train"


# ---- full pipeline with fake services ----
def test_shape_and_train_option():
    res, _ = run()
    assert set(res) == {"options", "notices", "weather", "walk_limit_km"}
    assert res["walk_limit_km"] == 1.2
    assert res["weather"] == {"raining": False, "simulated": False, "known": True}
    keys = {"name", "minutes", "cost", "walk_km", "covered_km", "open_km", "over_limit",
            "badges", "why", "legs"}
    for o in res["options"]:
        assert set(o) == keys
        for leg in o["legs"]:
            assert "from" in leg and "to" in leg
    train = [o for o in res["options"] if any(l["mode"] == "train" for l in o["legs"])]
    assert train
    leg = next(l for l in train[0]["legs"] if l["mode"] == "train")
    assert leg["segments"] and leg["from_station"] and leg["to_station"] and leg["fare"] > 0
    assert any(o["name"] == "Grab/Bolt" for o in res["options"])
    assert all(o["why"] is None for o in res["options"][1:])


def test_train_off_has_no_train():
    res, _ = run(prefs(train=False))
    assert all(l["mode"] != "train" for o in res["options"] for l in o["legs"])


def test_ehail_off_has_no_ehail():
    res, _ = run(prefs(ehail=False, walk="lots"))
    assert res["options"]
    assert all(l["mode"] != "ehail" for o in res["options"] for l in o["legs"])


def test_ehail_leg_price_and_wait():
    res, _ = run(prefs(train=False))
    e = next(o for o in res["options"] if o["name"] == "Grab/Bolt")["legs"][0]
    assert set(e) >= {"km", "min", "rm", "path", "routed"}
    assert "covered_share" not in e
    drive = e["min"] - EHAIL_WAIT_MIN
    assert e["rm"][1] == round(e["rm"][0] * 1.7)
    assert e["rm"][0] == max(6, round(2.5 + e["km"] + 0.2 * drive))


def test_walk_leg_cover_fields():
    res, _ = run(prefs(train=False, ehail=False, walk="lots"), FakeServices(cover=0.5))
    o = res["options"][0]
    leg = o["legs"][0]
    assert o["name"] == "Walk"
    assert 0.3 < leg["covered_share"] <= 1
    assert leg["covered_paths"]
    assert o["covered_km"] > 0 and o["open_km"] == round(o["walk_km"] - o["covered_km"], 2)


def test_filter_drops_over_limit():
    res, _ = run(prefs(walk="little"))
    assert res["options"]
    assert all(o["walk_km"] <= 0.5 and not o["over_limit"] for o in res["options"])
    assert engine.NOTICE_OVER_LIMIT not in res["notices"]


def test_all_over_limit_flagged():
    res, _ = run(prefs(train=False, ehail=False, walk="little"))
    assert [o["name"] for o in res["options"]] == ["Walk"]
    assert res["options"][0]["over_limit"] is True
    assert "Every route needs more walking than you chose." in res["notices"]


def test_mobility_cap_and_notice():
    res, _ = run(prefs(mobility=True, walk="lots"))
    assert res["walk_limit_km"] == 0.3
    assert ("Stairs, lifts and kerbs are not checked yet. Gomy only keeps walking short."
            in res["notices"])
    res2, _ = run(prefs(mobility=False, walk="lots"))
    assert res2["walk_limit_km"] == 2.5
    assert not any("Stairs" in n for n in res2["notices"])


def test_early_hours_notice():
    msg = "Rapid KL trains run about 6am to midnight, so they may be closed now."
    res, _ = run(prefs(now=datetime(2026, 12, 5, 3, 0)))
    assert msg in res["notices"]
    res, _ = run(prefs(now=datetime(2026, 12, 5, 3, 0), train=False))
    assert msg not in res["notices"]
    res, _ = run(prefs(now=datetime(2026, 12, 5, 6, 0)))
    assert msg not in res["notices"]


def test_unrouted_notice_and_flag():
    res, _ = run(svc=FakeServices(route_ok=False))
    assert ("Street router did not answer for some parts, so they are straight-line estimates."
            in res["notices"])
    legs = [l for o in res["options"] for l in o["legs"] if l["mode"] in ("walk", "ehail")]
    assert any(l["routed"] is False for l in legs)
    assert all(l["min"] >= 1 for l in legs)


def test_routed_has_no_unrouted_notice():
    res, _ = run()
    assert engine.NOTICE_UNROUTED not in res["notices"]


def test_weather_simulated_and_unknown():
    res, _ = run(prefs(simulate_rain=True), FakeServices(rain=False))
    assert res["weather"] == {"raining": True, "simulated": True, "known": True}

    class Unknown(FakeServices):
        def rain_now(self, lat, lon):
            return None
    res, _ = run(svc=Unknown())
    assert res["weather"] == {"raining": False, "simulated": False, "known": False}


def test_sorted_by_score_and_badges_present():
    res, _ = run()
    scores = [score(o, "mix", False) for o in res["options"]]
    assert scores == sorted(scores)
    assert any("Fastest" in o["badges"] for o in res["options"])


def test_does_not_mutate_cached_route_results():
    shared = {"km": 1.0, "min": 10.0, "path": [[3.1, 101.6], [3.2, 101.7]], "routed": True}
    snap = {"km": 1.0, "min": 10.0, "path": [[3.1, 101.6], [3.2, 101.7]], "routed": True}

    class Shared(FakeServices):
        def route(self, profile, a, b):
            return shared
    run(prefs(), Shared())
    assert shared == snap


def test_routes_deduplicated():
    res, svc = run()
    assert len(svc.route_calls) == len(set(svc.route_calls))
    assert len(svc.route_calls) <= 12


def test_engine_has_no_module_level_services_import():
    assert not hasattr(engine, "services")


# ---- fix round 1 ----
def test_full_cover_never_negative_open_km():
    class Over(FakeServices):
        def measure_cover(self, path):
            return engine.path_length_km(path) * 1.5, [list(path)]
    res, _ = run(prefs(train=False, ehail=False, walk="lots"), Over())
    o = res["options"][0]
    assert o["open_km"] >= 0 and o["covered_km"] <= o["walk_km"]
    assert o["legs"][0]["covered_share"] <= 1


def test_why_money_rounds_half_up():
    top = opt(10, [8.5, 8.5], name="A")
    other = opt(10, [0, 0], name="B")
    assert _why([top, other]) == "RM9 more than B"
    assert _why([other, top]) == "RM9 cheaper than A"


def test_why_walk_threshold_exact_0_2():
    top = opt(10, [5, 5], 0.7, name="A")
    other = opt(10, [5, 5], 0.5, name="B")
    assert _why([top, other]) == "0.2 km more walking than B"


def test_unrouted_notice_only_for_returned_options():
    class FootFails(FakeServices):
        def route(self, profile, a, b):
            return None if profile == "foot" else super().route(profile, a, b)
    res, _ = run(prefs(train=False, walk="little"), FootFails())
    assert [o["name"] for o in res["options"]] == ["Grab/Bolt"]
    assert engine.NOTICE_UNROUTED not in res["notices"]


def test_plan_deadline_makes_remaining_legs_unrouted(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(engine, "_clock", lambda: now[0])

    class Slow(FakeServices):
        def route(self, profile, a, b):
            r = super().route(profile, a, b)
            now[0] += 21  # the first routed leg uses up the whole 20 s budget
            return r

    res, svc = run(svc=Slow())
    assert len(svc.route_calls) == 1
    assert engine.NOTICE_UNROUTED in res["notices"]
    legs = [l for o in res["options"] for l in o["legs"] if l["mode"] in ("walk", "ehail")]
    assert any(l["routed"] is False for l in legs)
    assert all(l["min"] >= 1 and len(l["path"]) == 2 for l in legs if not l["routed"])


def test_long_walk_only_leg_is_not_routed_when_other_candidates_exist():
    res, svc = run()  # KL Sentral -> Pavilion is about 3.3 km straight
    assert ("foot", KL_SENTRAL, PAVILION) not in svc.route_calls
    assert all(l["mode"] != "walk" or len(o["legs"]) > 1 for o in res["options"] for l in o["legs"])


def test_long_walk_only_leg_is_routed_when_it_is_the_only_option():
    res, svc = run(prefs(train=False, ehail=False))
    assert ("foot", KL_SENTRAL, PAVILION) in svc.route_calls
    assert res["options"][0]["legs"][0]["routed"] is True


def test_short_walk_only_leg_is_still_routed():
    a, b = KL_SENTRAL, (3.1370, 101.6890)
    res, svc = run(o=a, d=b)
    assert ("foot", a, b) in svc.route_calls
