from datetime import datetime, timedelta

import pytest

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
T0 = int(datetime(2026, 12, 5, 0, 0, tzinfo=engine.KL_TZ).timestamp())  # 5 Dec 00:00 KL
HOURS = 96
DRY_HOUR = {"precip": 0.0, "prob": 0, "code": 1, "feels": 30.0, "uv": 2.0, "gust": 15.0}
RAIN_HOUR = {"precip": 1.0, "prob": 90, "code": 61}


def kl_ts(hour, minute=0):
    """Unix time of 5 Dec 2026 hour:minute KL (hour may run past 23)."""
    return T0 + hour * 3600 + minute * 60


class FakeServices:
    """wx: {hour since 5 Dec 00:00 KL: forecast overrides} or callable(lat, lon, hour).
    air: {hour: us_aqi} (default 40). forecast_ok / air_ok False makes that source fail."""

    def __init__(self, route_ok=True, rain=False, cover=0.0, wx=None, air=None,
                 forecast_ok=True, air_ok=True):
        self.route_ok, self.rain, self.cover = route_ok, rain, cover
        self.wx, self.air = wx or {}, air or {}
        self.forecast_ok, self.air_ok = forecast_ok, air_ok
        self.route_calls, self.forecast_calls, self.air_calls = [], [], []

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

    def forecast(self, lat, lon):
        self.forecast_calls.append((lat, lon))
        if not self.forecast_ok:
            return None
        rows = []
        for h in range(HOURS):
            row = {"t": kl_ts(h), **DRY_HOUR, "is_day": int(7 <= h % 24 < 19)}
            if self.rain:
                row.update(RAIN_HOUR)
            row.update((self.wx(lat, lon, h) if callable(self.wx) else self.wx.get(h)) or {})
            rows.append(row)
        return rows

    def air_quality(self, lat, lon):
        self.air_calls.append((lat, lon))
        if not self.air_ok:
            return None
        return [{"t": kl_ts(h), "aqi": self.air.get(h, 40), "pm25": 8.0} for h in range(HOURS)]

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
    assert score(cheap_slow, "budget") < score(fast_dear, "budget")
    assert score(fast_dear, "fastest") < score(cheap_slow, "fastest")
    assert score(cheap_slow, "mix") == 30 + 2.0 * 2


def test_score_adds_weather_penalty():
    o = opt(10, [0, 0])
    assert score(o, "mix") == 10
    o["weather_penalty"] = 12.5
    assert score(o, "mix") == 22.5


def test_score_counts_walking_by_walk_setting():
    o = opt(10, [0, 0], walk_km=1.2)  # 15 walking minutes
    assert score(o, "mix", "lots") == 10 + 0.4 * 15
    assert score(o, "mix", "some") == 10 + 15
    assert score(o, "mix", "little") == 10 + 2 * 15
    assert score(o, "mix", "lots", mobility=True) == 10 + 3 * 15
    # a walk-free trip beats a slightly quicker one with a long walk
    assert score(opt(25, [3, 3]), "mix") < score(opt(20, [2, 2], walk_km=1.0), "mix")


def test_score_counts_changes():
    two = {**opt(20, [0, 0]), "legs": [{"mode": "ehail"}, {"mode": "train", "segments": [1]}]}
    assert score(two, "mix") == 20 + engine.TRANSFER_PENALTY_MIN


def test_fewer_changes_puts_a_direct_ride_ahead():
    direct = {**opt(30, [0, 0]), "legs": [{"mode": "bus"}]}
    change = {**opt(22, [0, 0]), "legs": [{"mode": "bus"}, {"mode": "train", "segments": [1]}]}
    assert score(change, "mix") < score(direct, "mix")
    assert score(direct, "mix", fewer_changes=True) < score(change, "mix", fewer_changes=True)
    assert score(change, "mix", fewer_changes=True) == 22 + (
        engine.TRANSFER_PENALTY_MIN + engine.FEWER_CHANGES_PENALTY_MIN)


def test_badges_and_ties():
    a, b = opt(10, [5, 5], 1.0), opt(10, [8, 8], 0.2)
    _badges([a, b])
    assert a["badges"] == ["Fastest", "Cheapest"]
    assert b["badges"] == ["Fastest", "Least walking"]
    only = opt(5, [0, 0], 0)
    _badges([only])
    assert only["badges"] == []  # nothing to compare with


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
    assert set(res) == {"options", "notices", "weather", "walk_limit_km", "depart",
                        "depart_is_now", "bus_loading"}
    assert res["walk_limit_km"] == 1.2
    assert res["depart"] == "2026-12-05T14:00:00+08:00" and res["depart_is_now"] is True
    assert res["weather"] == {"raining": False, "simulated": False, "known": True,
                              "level": "ok", "summary": "Dry for your trip", "hazards": []}
    keys = {"name", "minutes", "cost", "walk_km", "covered_km", "open_km", "over_limit",
            "badges", "why", "legs", "arrive", "hazards", "weather_penalty", "breaks",
            "access_penalty"}
    for o in res["options"]:
        assert set(o) == keys
        assert o["hazards"] == [] and o["weather_penalty"] == 0.0
        for leg in o["legs"]:
            assert "from" in leg and "to" in leg
            assert leg["hazards"] == [] and leg["start"] < leg["end"]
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
    o = next(o for o in res["options"] if o["name"] == "Walk")
    leg = o["legs"][0]
    assert 0.3 < leg["covered_share"] <= 1
    assert leg["covered_paths"]
    assert o["covered_km"] > 0 and o["open_km"] == round(o["walk_km"] - o["covered_km"], 2)


def test_walk_legs_have_access_fields_by_default():
    res, _ = run(prefs(train=False, ehail=False, walk="lots"), FakeServices())
    leg = next(l for o in res["options"] for l in o["legs"] if l["mode"] == "walk")
    assert {key: leg[key] for key in ("width_class", "surface", "steps", "access_source")} == {
        "width_class": None, "surface": None, "steps": None, "access_source": None}


def test_step_free_access_penalty_and_notices():
    svc = FakeServices()
    svc.osm_access = lambda path: {"width_class": None, "surface": None, "steps": True}
    nearby = (KL_SENTRAL[0] + 0.0015, KL_SENTRAL[1])
    res, _ = run(prefs(step_free=True, train=False, ehail=False), svc, d=nearby)
    [walk] = res["options"]
    leg = next(l for l in walk["legs"] if l["mode"] == "walk")
    assert res["walk_limit_km"] == engine.STEP_FREE_WALK_CAP
    assert leg["steps"] is True and leg["access_source"] == "osm"
    assert walk["access_penalty"] == engine.ACCESS_HAZARD_MIN
    assert engine.NOTICE_ACCESS_UNVERIFIED in res["notices"]
    assert engine.NOTICE_ACCESS_HAZARD in res["notices"]


@pytest.mark.parametrize("report_type, field, value", [
    ("narrow_path", "width_class", "narrow"),
    ("uneven_surface", "surface", "uneven"),
    ("no_ramp", "steps", True),
])
def test_attach_reports_annotates_matching_walk_leg(report_type, field, value):
    legs = [
        {"mode": "walk", "path": [[3.1, 101.6], [3.1, 101.601]],
         "width_class": None, "surface": None, "steps": None, "access_source": None},
        {"mode": "walk", "path": [[3.2, 101.7], [3.2, 101.701]],
         "width_class": None, "surface": None, "steps": None, "access_source": None},
    ]
    report = {"type": report_type, "lat": 3.2, "lon": 101.7}
    result = {"options": [{"legs": legs}], "notices": []}
    engine.attach_reports(result, [report])
    assert legs[0][field] is None
    assert legs[1][field] == value and legs[1]["access_source"] == "report"


def test_filter_drops_over_limit():
    res, _ = run(prefs(walk="little"))
    assert res["options"]
    assert all(o["walk_km"] <= 0.5 and not o["over_limit"] for o in res["options"])
    assert engine.NOTICE_OVER_LIMIT not in res["notices"]


def test_all_over_limit_flagged(monkeypatch):
    monkeypatch.setattr(engine, "RELAX_WHEN_NOTHING_FITS", False)
    res, _ = run(prefs(train=False, ehail=False, walk="lots"))
    assert [o["name"] for o in res["options"]] == ["Walk"]
    assert res["options"][0]["over_limit"] is True
    assert "Every route needs more walking than you chose." in res["notices"]


def test_nothing_fits_shows_every_other_way_marked():
    # Grab and trains off, little walking: the walk alone breaks the settings,
    # so the other ways are offered, each saying what it breaks
    res, _ = run(prefs(train=False, ehail=False, walk="little"))
    names = [o["name"] for o in res["options"]]
    assert "Grab/Bolt" in names and any("Train" in n for n in names)
    assert "Walk" not in names  # a long walk-only trip is never offered beside other ways
    assert engine.NOTICE_RELAXED in res["notices"]
    assert engine.NOTICE_OVER_LIMIT not in res["notices"]
    for o in res["options"]:
        assert o["over_limit"] is True and o["breaks"]
    grab = next(o for o in res["options"] if o["name"] == "Grab/Bolt")
    assert grab["breaks"] == ["Uses Grab/Bolt, which you turned off"]
    train = next(o for o in res["options"] if "Train" in o["name"])
    assert "Uses the train, which you turned off" in train["breaks"]


def test_settings_that_fit_have_no_breaks():
    res, _ = run()
    assert res["options"] and all(o["breaks"] == [] for o in res["options"])
    assert engine.NOTICE_RELAXED not in res["notices"]


def test_long_walk_only_never_beside_other_ways():
    # lots of walking allows a long trip, but past the walk-only cap it is dropped
    res, _ = run(prefs(walk="little"), o=KL_SENTRAL, d=PAVILION)
    assert all(not (all(l["mode"] == "walk" for l in o["legs"]) and o["walk_km"] > 1.5)
               for o in res["options"])


def test_short_walk_only_kept_when_it_breaks_nothing_else():
    res, _ = run(prefs(train=False, ehail=False, walk="lots"))
    assert "Walk" in [o["name"] for o in res["options"]]


def test_mobility_cap_and_notice():
    res, _ = run(prefs(mobility=True, step_free=False, walk="lots"))
    assert res["walk_limit_km"] == 0.3
    assert engine.NOTICE_MOBILITY in res["notices"]
    res2, _ = run(prefs(mobility=False, walk="lots"))
    assert res2["walk_limit_km"] == 2.5
    assert engine.NOTICE_MOBILITY not in res2["notices"]


def test_step_free_notice_replaces_mobility_notice():
    res, _ = run(prefs(mobility=True, step_free=True, walk="lots"))
    assert engine.NOTICE_MOBILITY not in res["notices"]
    assert engine.NOTICE_ACCESS_UNVERIFIED in res["notices"]


def test_trains_left_out_while_closed():
    def trains(res):
        return [o for o in res["options"] if any(l["mode"] == "train" for l in o["legs"])]

    res, _ = run(prefs(now=datetime(2026, 12, 5, 3, 0)))
    assert engine.NOTICE_TRAINS_CLOSED in res["notices"]
    assert engine.NOTICE_EARLY not in res["notices"]
    assert res["options"] and not trains(res)
    res, _ = run(prefs(now=datetime(2026, 12, 5, 3, 0), train=False))
    assert engine.NOTICE_TRAINS_CLOSED not in res["notices"]
    res, _ = run(prefs(now=datetime(2026, 12, 5, 6, 0)))
    assert engine.NOTICE_TRAINS_CLOSED not in res["notices"] and trains(res)


def test_long_walk_shown_after_all_is_routed_not_straight(monkeypatch):
    # 3am, no Grab/Bolt, trains closed: the long walk-only trip is all that is left,
    # so it must follow the streets rather than be a straight-line estimate
    monkeypatch.setattr(engine, "RELAX_WHEN_NOTHING_FITS", False)
    res, svc = run(prefs(now=datetime(2026, 12, 5, 3, 0), ehail=False, walk="little"))
    [walk] = res["options"]
    assert walk["name"] == "Walk" and walk["over_limit"] is True
    assert all(l["routed"] for l in walk["legs"])
    assert engine.NOTICE_UNROUTED not in res["notices"]
    assert walk["badges"] == [] and walk["why"] is None


def test_dominated_options_are_dropped():
    walk = opt(42, [0, 0], 3.4)
    train = opt(99, [3, 3], 3.68)          # slower, dearer, more walking
    grab = opt(15, [10, 14], 0)
    assert engine.drop_dominated([walk, train, grab]) == [walk, grab]
    # a drier option is not dominated even when it is slower
    wet = {**opt(30, [0, 0], 1.0), "weather_penalty": 15}
    dry = {**opt(35, [0, 0], 1.0, open_km=0.1), "weather_penalty": 0}
    assert engine.drop_dominated([wet, dry]) == [wet, dry]
    # identical options are both kept
    a, b = opt(10, [1, 1], 0.5), opt(10, [1, 1], 0.5)
    assert engine.drop_dominated([a, b]) == [a, b]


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
    res, svc = run(prefs(simulate_rain=True), FakeServices(rain=False))
    w = res["weather"]
    assert (w["raining"], w["simulated"], w["known"], w["level"]) == (True, True, True, "watch")
    assert w["summary"] == "Rain likely from about 2pm"
    assert svc.forecast_calls == [] and svc.air_calls == []

    res, _ = run(svc=FakeServices(forecast_ok=False))
    assert res["weather"] == {"raining": False, "simulated": False, "known": False,
                              "level": "ok", "summary": None, "hazards": []}


def test_sorted_by_score_and_badges_present():
    res, _ = run()
    scores = [score(o, "mix", "some") for o in res["options"]]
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


# ---- route choice: walking, feeders, hybrids ----
UM = (3.1257602, 101.6558796)
KLCC = (3.1579, 101.7123)


def test_no_long_walk_to_a_station():
    for walk in ("little", "some", "lots"):
        res, _ = run(prefs(walk=walk), o=UM, d=KLCC)
        cap = engine.ACCESS_WALK_KM[walk] * engine.ACCESS_ROUTED_SLACK
        for op in res["options"]:
            if len(op["legs"]) > 1:
                assert all(l["km"] <= cap for l in op["legs"] if l["mode"] == "walk"), op["name"]


def test_grab_to_station_only_where_no_station_is_walkable():
    # KL Sentral and Pavilion both have a station on the doorstep: no Grab/Bolt feeders
    res, _ = run()
    for op in res["options"]:
        modes = [l["mode"] for l in op["legs"]]
        assert not ("ehail" in modes and "train" in modes), op["name"]
    # UM has no station within walking reach, so the train is reached by Grab/Bolt
    res, _ = run(o=UM, d=KLCC)
    assert any([l["mode"] for l in op["legs"]][:2] == ["ehail", "train"] for op in res["options"])


def test_pointless_hybrid_dropped():
    direct = {**opt(20, [10, 16]), "legs": [{"mode": "ehail"}]}
    hybrid = {**opt(30, [9, 15]), "legs": [{"mode": "ehail"}, {"mode": "train"}]}
    useful = {**opt(30, [4, 6]), "legs": [{"mode": "ehail"}, {"mode": "train"}]}
    assert engine._drop_pointless_hybrids([direct, hybrid, useful]) == [direct, useful]


def test_one_option_per_name():
    a, b, c = opt(10, [1, 1], name="Train + Walk"), opt(12, [1, 1], name="Train + Walk"), opt(5, [9, 9], name="Grab/Bolt")
    assert engine._one_per_name([a, b, c]) == [a, c]


def test_walking_preference_reorders_options():
    little, _ = run(prefs(walk="little", priority="mix"))
    lots, _ = run(prefs(walk="lots", priority="mix"))
    assert little["options"][0]["walk_km"] <= lots["options"][0]["walk_km"]
