"""Trip weather: timeline, hazards, penalties and the weather summary."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

import engine
import services
from engine import _hazard_text, _hour_hazards, _merge_hour, clock_label, distance_text, station_name
from test_engine import KL_SENTRAL, PAVILION, RAIN_HOUR, FakeServices, kl_ts, prefs, run

NEAR = (3.1370, 101.6890)          # about 0.5 km walk from KL Sentral
VERY_NEAR = (3.1355, 101.6875)     # about 0.25 km walk
WALK_ONLY = dict(train=False, ehail=False, walk="lots")
ALL_DAY = range(96)
STORM = {"code": 95, "precip": 12.0, "prob": 100}
DOWNPOUR = {"code": 65, "precip": 8.0, "prob": 100}
HOT = {"feels": 37.2}
FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def no_relaxed_pass(monkeypatch):
    # these tests look at the weather on one walk, not at the other ways to go
    monkeypatch.setattr(engine, "RELAX_WHEN_NOTHING_FITS", False)


def every_hour(**row):
    return {h: row for h in ALL_DAY}


def walk_only(wx=None, o=KL_SENTRAL, d=NEAR, air=None, cover=0.0, **kw):
    svc = FakeServices(wx=wx, air=air, cover=cover)
    res, _ = run(prefs(**{**WALK_ONLY, **kw}), svc, o=o, d=d)
    assert [op["name"] for op in res["options"]] == ["Walk"]
    return res, res["options"][0], svc


def kinds(hazards):
    return [h["kind"] for h in hazards]


# ---- small text helpers ----
@pytest.mark.parametrize("hour, minute, label", [
    (17, 40, "5:40pm"), (18, 0, "6pm"), (12, 0, "12pm"), (0, 5, "12:05am"), (17, 38, "5:40pm"),
    (17, 37, "5:35pm"), (11, 58, "12pm"), (23, 58, "12am"), (9, 5, "9:05am"),
])
def test_clock_label(hour, minute, label):
    assert clock_label(kl_ts(hour, minute)) == label


def test_station_name_matches_web_rules():
    assert station_name("PASAR SENI") == "Pasar Seni"
    assert station_name("KL SENTRAL") == "KL Sentral"
    assert station_name("  kuala-LUMPUR  city ") == "Kuala-Lumpur City"
    assert station_name("SS 15") == "SS 15"
    assert station_name("usj7") == "USJ7"


def test_distance_text():
    assert distance_text(0.6) == "600 m"
    assert distance_text(0.044) == "40 m"
    assert distance_text(0.995) == "1.0 km"
    assert distance_text(1.25) == "1.3 km"


def test_hazard_texts_match_spec_examples():
    walk = {"mode": "walk", "km": 0.6, "covered_km": 0.2, "target": "Pasar Seni"}
    assert _hazard_text("rain", "watch", kl_ts(17, 40), 80, walk) == (
        "Rain likely around 5:40pm on your 600 m walk to Pasar Seni. 200 m of it is covered.")
    open_walk = {**walk, "covered_km": 0.0}
    assert _hazard_text("rain", "watch", kl_ts(17, 40), 80, open_walk) == (
        "Rain likely around 5:40pm on your 600 m walk to Pasar Seni.")
    # a moderate chance is a chance, not "rain likely"
    assert _hazard_text("rain", "watch", kl_ts(11, 25), 43, open_walk) == (
        "Showers possible (43%) around 11:25am on your 600 m walk to Pasar Seni.")
    assert _hazard_text("rain", "watch", kl_ts(11, 25), None, open_walk).startswith("Rain likely")
    assert _hazard_text("downpour", "warning", kl_ts(18), 9.0, {"mode": "ehail"}) == (
        "Heavy rain around 6pm. Roads may flood and rides may be slow.")
    assert _hazard_text("storm", "warning", kl_ts(18), None, open_walk) == (
        "Thunderstorm likely around 6pm. Avoid open walks and shelter indoors if you hear thunder.")
    assert _hazard_text("storm", "warning", kl_ts(18), None, {"mode": "ehail"}) == (
        "Thunderstorm likely around 6pm. Roads may flood and rides may be slow.")
    nine = {**open_walk, "km": 0.9}
    assert _hazard_text("heat", "watch", kl_ts(14), 37.2, nine) == (
        "Feels like 37°C around 2pm on your 900 m walk. Bring water.")
    assert _hazard_text("uv", "watch", kl_ts(13), 9.2, nine) == (
        "UV is very high (9) around 1pm. Cover up on the walk.")
    assert _hazard_text("haze", "warning", kl_ts(17), 160, nine) == (
        "Air quality is unhealthy (AQI 160) around 5pm. Consider a mask for the walk.")
    assert _hazard_text("wind", "watch", kl_ts(16), 60.4, nine) == (
        "Strong gusts up to 60 km/h around 4pm.")
    # area versions name no walk
    assert _hazard_text("rain", "watch", kl_ts(18), 75) == "Rain likely around 6pm."
    assert _hazard_text("heat", "warning", kl_ts(14), 41) == (
        "Feels like 41°C around 2pm. Bring water and rest in the shade.")


# ---- thresholds and dedupe (one cell-hour) ----
@pytest.mark.parametrize("row, expected", [
    ({"prob": 49, "precip": 0.29, "code": 3}, {}),
    ({"prob": 50}, {"rain": "watch"}),
    ({"precip": 0.3}, {"rain": "watch"}),
    ({"code": 61}, {"rain": "watch"}),
    ({"code": 80}, {"rain": "watch"}),
    ({"precip": 7.5}, {"rain": "watch"}),
    ({"precip": 7.6}, {"downpour": "warning", "rain": "watch"}),
    ({"code": 82}, {"downpour": "warning", "rain": "watch"}),
    ({"code": 95}, {"storm": "warning", "rain": "watch"}),
    # a drizzle code or a trace of rain at a low chance is not rain
    ({"code": 51, "precip": 0.1, "prob": 13}, {}),
    ({"code": 61, "precip": 0.4, "prob": 20}, {}),
    ({"code": 95, "prob": 10}, {}),
    ({"code": 61, "precip": 0.4, "prob": 40}, {"rain": "watch"}),
    ({"precip": 9, "prob": 10}, {"downpour": "warning"}),
    ({"feels": 34.9, "is_day": 1}, {}),
    ({"feels": 35, "is_day": 1}, {"heat": "watch"}),
    ({"feels": 40, "is_day": 1}, {"heat": "warning"}),
    ({"feels": 41, "is_day": 0}, {}),
    ({"feels": 41, "is_day": None}, {}),
    ({"uv": 7.9}, {}), ({"uv": 8}, {"uv": "watch"}), ({"uv": 11}, {"uv": "warning"}),
    ({"gust": 49.9}, {}), ({"gust": 50}, {"wind": "watch"}), ({"gust": 70}, {"wind": "warning"}),
    ({"precip": None, "prob": None, "code": None, "feels": None, "uv": None, "gust": None}, {}),
])
def test_hour_thresholds(row, expected):
    got = _hour_hazards(row, None)
    assert {k: v[0] for k, v in got.items()} == expected


@pytest.mark.parametrize("aqi, expected", [(100, {}), (101, {"haze": "watch"}),
                                           (151, {"haze": "warning"}), (None, {})])
def test_haze_thresholds(aqi, expected):
    assert {k: v[0] for k, v in _hour_hazards(None, {"aqi": aqi}).items()} == expected


def test_merge_hour_dedupe_and_worst_value():
    storm = _merge_hour([_hour_hazards({"code": 95, "precip": 9}, None)])
    assert set(storm) == {"storm"}
    downpour = _merge_hour([_hour_hazards({"precip": 8}, None)])
    assert set(downpour) == {"downpour"}
    # a storm in one cell hides rain in the other cell for the same hour
    assert set(_merge_hour([_hour_hazards({"code": 61}, None),
                            _hour_hazards({"code": 96}, None)])) == {"storm"}
    both = _merge_hour([_hour_hazards({"feels": 36, "is_day": 1}, None),
                        _hour_hazards({"feels": 41, "is_day": 1}, None)])
    assert both == {"heat": ("warning", 41)}


# ---- timeline ----
def test_timeline_from_depart():
    res, _ = run(prefs(depart=datetime(2026, 12, 5, 17, 30)))
    assert res["depart"] == "2026-12-05T17:30:00+08:00" and res["depart_is_now"] is False
    for op in res["options"]:
        legs = op["legs"]
        assert legs[0]["start"] == res["depart"]
        for a, b in zip(legs, legs[1:]):
            assert b["start"] == a["end"]
        for leg in legs:
            span = (datetime.fromisoformat(leg["end"]) - datetime.fromisoformat(leg["start"]))
            assert span.total_seconds() == 60 * leg["min"]
        assert op["arrive"] == legs[-1]["end"]
        total = datetime.fromisoformat(op["arrive"]) - datetime.fromisoformat(res["depart"])
        assert total.total_seconds() == 60 * op["minutes"]


def test_depart_now_drops_seconds_and_converts_offsets():
    res, _ = run(prefs(now=datetime(2026, 12, 5, 14, 0, 42, 5)))
    assert res["depart"] == "2026-12-05T14:00:00+08:00" and res["depart_is_now"] is True
    res, _ = run(prefs(depart=datetime(2026, 12, 5, 9, 30, tzinfo=timezone.utc)))
    assert res["depart"] == "2026-12-05T17:30:00+08:00"


def test_leg_hazard_time_is_when_the_traveller_gets_there():
    res, op, _ = walk_only({17: RAIN_HOUR}, depart=datetime(2026, 12, 5, 17, 40))
    leg = op["legs"][0]
    assert leg["hazards"] == [{
        "kind": "rain", "level": "watch", "at": "2026-12-05T17:40:00+08:00",
        "text": "Rain likely around 5:40pm on your 510 m walk to your destination."}]
    assert op["hazards"] == leg["hazards"]
    # an hour that starts mid-leg is reported at its start
    res, op, _ = walk_only({18: RAIN_HOUR}, depart=datetime(2026, 12, 5, 17, 57))
    assert op["legs"][0]["hazards"][0]["at"] == "2026-12-05T18:00:00+08:00"
    assert "around 6pm" in op["legs"][0]["hazards"][0]["text"]
    # an hour after the leg ends does not count
    res, op, _ = walk_only({18: RAIN_HOUR}, depart=datetime(2026, 12, 5, 17, 40))
    assert op["hazards"] == [] and op["weather_penalty"] == 0.0


def test_walk_to_station_names_station_and_cover():
    svc = FakeServices(wx={14: RAIN_HOUR}, cover=0.4)
    res, _ = run(prefs(), svc)
    op = next(o for o in res["options"] if o["name"] == "Train + Walk")
    first = op["legs"][0]
    assert op["legs"][1]["mode"] == "train"
    assert first["hazards"][0]["text"].startswith("Rain likely around 2pm on your ")
    assert " walk to KL Sentral. " in first["hazards"][0]["text"]
    assert first["hazards"][0]["text"].endswith(" of it is covered.")


# ---- per-leg rules ----
def test_each_kind_once_per_leg_worst_then_earliest():
    wx = {14: {**RAIN_HOUR, "feels": 36}, 15: {**RAIN_HOUR, "feels": 41}, 16: HOT}
    res, op, _ = walk_only(wx, d=PAVILION, depart=datetime(2026, 12, 5, 14, 30))
    leg = op["legs"][0]
    assert sorted(kinds(leg["hazards"])) == ["heat", "rain"]
    heat = next(h for h in leg["hazards"] if h["kind"] == "heat")
    rain = next(h for h in leg["hazards"] if h["kind"] == "rain")
    assert heat["level"] == "warning" and heat["at"] == "2026-12-05T15:00:00+08:00"
    assert rain["at"] == "2026-12-05T14:30:00+08:00"
    assert kinds(leg["hazards"]) == ["heat", "rain"]  # warning first


def test_storm_hour_hides_rain_but_other_hours_still_count():
    wx = {14: STORM, 15: RAIN_HOUR}
    res, op, _ = walk_only({14: STORM}, depart=datetime(2026, 12, 5, 14, 0))
    assert kinds(op["legs"][0]["hazards"]) == ["storm"]
    res, op, _ = walk_only({14: DOWNPOUR}, depart=datetime(2026, 12, 5, 14, 0))
    assert kinds(op["legs"][0]["hazards"]) == ["downpour"]
    res, op, _ = walk_only(wx, d=PAVILION, depart=datetime(2026, 12, 5, 14, 30))
    assert kinds(op["legs"][0]["hazards"]) == ["storm", "rain"]


def test_exposure_by_mode():
    wx = every_hour(**STORM, feels=38, uv=9, gust=60)
    svc = FakeServices(wx=wx, air={h: 160 for h in ALL_DAY})
    res, _ = run(prefs(walk="lots"), svc)
    seen_walk = set()
    for op in res["options"]:
        for leg in op["legs"]:
            if leg["mode"] == "train":
                assert leg["hazards"] == []
            elif leg["mode"] == "ehail":
                assert kinds(leg["hazards"]) == ["storm"]
                assert leg["hazards"][0]["text"].endswith("Roads may flood and rides may be slow.")
            elif leg["km"] >= engine.SUN_MIN_OPEN_KM:
                seen_walk |= set(kinds(leg["hazards"]))
    assert seen_walk == {"storm", "heat", "uv", "haze", "wind"}
    ehail = FakeServices(wx=every_hour(**RAIN_HOUR, uv=11, gust=80))
    res, _ = run(prefs(train=False, walk="little"), ehail)
    assert [o["name"] for o in res["options"]] == ["Grab/Bolt"]
    assert res["options"][0]["hazards"] == [] and res["options"][0]["weather_penalty"] == 0.0
    res, _ = run(prefs(train=False, walk="little"), FakeServices(wx=every_hour(**DOWNPOUR)))
    assert kinds(res["options"][0]["legs"][0]["hazards"]) == ["downpour"]


def test_uv_and_heat_need_0_3_km_open_walk():
    sunny = every_hour(feels=38, uv=9, gust=55)
    res, op, _ = walk_only(sunny, d=VERY_NEAR)
    assert op["walk_km"] < 0.3
    assert kinds(op["legs"][0]["hazards"]) == ["wind"]
    res, op, _ = walk_only(sunny)
    assert op["walk_km"] >= 0.3
    assert sorted(kinds(op["legs"][0]["hazards"])) == ["heat", "uv", "wind"]
    # mostly covered: open part under 0.3 km
    res, op, _ = walk_only(sunny, cover=0.6)
    assert op["open_km"] < 0.3
    assert kinds(op["legs"][0]["hazards"]) == ["wind"]


def test_option_hazards_max_3_one_per_kind_most_severe_first():
    wx = {14: {**RAIN_HOUR, "uv": 9, "gust": 55}, 15: {"feels": 41, "gust": 75}}
    res, op, _ = walk_only(wx, d=PAVILION, depart=datetime(2026, 12, 5, 14, 30),
                           air={14: 120})
    assert len(op["hazards"]) == 3
    assert [h["level"] for h in op["hazards"]][:2] == ["warning", "warning"]
    assert len(set(kinds(op["hazards"]))) == 3
    assert kinds(op["hazards"])[:2] == ["heat", "wind"]  # warnings at 3pm, then kind order
    for h in op["hazards"]:
        assert set(h) == {"kind", "level", "at", "text"}


# ---- penalties and ranking ----
def test_rain_penalty_needs_keep_dry():
    res, op, _ = walk_only(every_hour(**RAIN_HOUR))
    assert op["weather_penalty"] == round(15 * op["open_km"], 1) > 0
    res, op, _ = walk_only(every_hour(**RAIN_HOUR), keep_dry=False)
    assert op["weather_penalty"] == 0.0
    assert kinds(op["hazards"]) == ["rain"]  # still reported


def test_downpour_and_storm_penalties():
    res, op, _ = walk_only(every_hour(**DOWNPOUR))
    assert op["weather_penalty"] == round(25 * op["open_km"], 1)
    res, op, _ = walk_only(every_hour(**DOWNPOUR), keep_dry=False)
    assert op["weather_penalty"] == 0.0
    res, op, _ = walk_only(every_hour(**STORM), keep_dry=False)
    assert op["weather_penalty"] == round(40 * op["open_km"], 1)
    res, _ = run(prefs(train=False, walk="little", keep_dry=False),
                 FakeServices(wx=every_hour(**STORM)))
    ride = res["options"][0]
    assert ride["weather_penalty"] == round(0.3 * ride["legs"][0]["min"], 1)


def test_heat_haze_penalties_and_none_for_uv_wind():
    res, op, _ = walk_only(every_hour(feels=37))
    assert op["weather_penalty"] == round(4 * op["open_km"], 1)
    res, op, _ = walk_only(every_hour(feels=40))
    assert op["weather_penalty"] == round(10 * op["open_km"], 1)
    res, op, _ = walk_only(air={h: 120 for h in ALL_DAY}, cover=0.5)
    assert op["covered_km"] > 0
    assert op["weather_penalty"] == round(5 * op["walk_km"], 1)  # cover does not help
    res, op, _ = walk_only(air={h: 151 for h in ALL_DAY})
    assert op["weather_penalty"] == round(12 * op["walk_km"], 1)
    res, op, _ = walk_only(every_hour(uv=12, gust=80))
    assert sorted(kinds(op["hazards"])) == ["uv", "wind"] and op["weather_penalty"] == 0.0


def test_storm_drops_walk_below_ehail():
    dry, _ = run(prefs(), FakeServices(), o=KL_SENTRAL, d=NEAR)
    assert dry["options"][0]["name"] == "Walk"
    wet, _ = run(prefs(), FakeServices(wx=every_hour(**STORM)), o=KL_SENTRAL, d=NEAR)
    names = [o["name"] for o in wet["options"]]
    assert names.index("Grab/Bolt") < names.index("Walk")
    assert wet["options"][0]["name"] == "Grab/Bolt"
    assert wet["options"][0]["why"].endswith("less time out in the weather than Walk")


def test_keep_dry_off_keeps_storm_ranking_but_not_rain():
    rain, _ = run(prefs(keep_dry=False), FakeServices(wx=every_hour(**RAIN_HOUR)), d=NEAR)
    assert rain["options"][0]["name"] == "Walk"
    assert all(o["weather_penalty"] == 0.0 for o in rain["options"])
    storm, _ = run(prefs(keep_dry=False), FakeServices(wx=every_hour(**STORM)), d=NEAR)
    assert storm["options"][0]["name"] != "Walk"


# ---- unknown, simulated and cells ----
def _assert_no_weather(res):
    assert res["weather"] == {"raining": False, "simulated": False, "known": False,
                              "level": "ok", "summary": None, "hazards": []}
    for op in res["options"]:
        assert op["hazards"] == [] and op["weather_penalty"] == 0.0 and op["arrive"]
        assert all(leg["hazards"] == [] and leg["start"] and leg["end"] for leg in op["legs"])


def test_unknown_forecast_means_no_weather():
    res, _ = run(svc=FakeServices(forecast_ok=False, air={h: 300 for h in ALL_DAY}))
    _assert_no_weather(res)

    class Bare:  # older services object without forecast/air_quality
        def route(self, profile, a, b):
            return None

        def measure_cover(self, path):
            return 0.0, []
    res, _ = run(svc=Bare())
    _assert_no_weather(res)


def test_air_unknown_still_gives_forecast_hazards():
    svc = FakeServices(wx=every_hour(**RAIN_HOUR), air_ok=False)
    res, _ = run(prefs(**WALK_ONLY), svc, d=NEAR)
    assert res["weather"]["known"] is True
    assert kinds(res["options"][0]["hazards"]) == ["rain"]


def test_simulated_rain_makes_no_weather_calls(monkeypatch):
    svc = FakeServices(air={h: 200 for h in ALL_DAY})
    res, _ = run(prefs(simulate_rain=True, **WALK_ONLY), svc, d=NEAR)
    assert svc.forecast_calls == [] and svc.air_calls == []
    op = res["options"][0]
    assert kinds(op["hazards"]) == ["rain"]  # air is unknown, so no haze
    assert op["weather_penalty"] == round(15 * op["open_km"], 1)
    assert res["weather"]["simulated"] is True and res["weather"]["raining"] is True

    # with the real services module: no HTTP request at all for weather
    urls = []
    monkeypatch.setattr(services, "http_get_json",
                        lambda u, timeout=12: urls.append(u) or {})
    monkeypatch.setattr(services, "route", lambda profile, a, b: None)
    monkeypatch.setattr(services, "measure_cover", lambda path: (0.0, []))
    res = engine.plan(*KL_SENTRAL, *NEAR, prefs(simulate_rain=True), services=services)
    assert urls == []
    assert res["weather"]["summary"] == "Rain likely from about 2pm"


def test_at_most_6_cells_per_plan():
    svc = FakeServices()
    wx = engine._TripWeather(svc, simulated=False)
    wx.fetch([(3.0 + 0.1 * i, 101.5) for i in range(4)])
    wx.fetch([(3.0 + 0.1 * i, 101.6) for i in range(10)])
    assert len(svc.forecast_calls) == len(set(svc.forecast_calls)) == 6
    assert len(svc.air_calls) == 6
    wx.fetch([(3.0, 101.5)])  # already fetched: no new call
    assert len(svc.forecast_calls) == 6


def test_points_past_the_cell_cap_use_nearest_cell(monkeypatch):
    monkeypatch.setattr(engine, "WEATHER_CELL_DEG", 0.0005)  # every point its own cell
    monkeypatch.setattr(engine, "MAX_WEATHER_CELLS", 3)
    svc = FakeServices(wx=every_hour(**RAIN_HOUR))
    res, _ = run(prefs(walk="lots"), svc)
    assert len(svc.forecast_calls) == len(set(svc.forecast_calls)) == 3
    for op in res["options"]:
        for leg in op["legs"]:
            if leg["mode"] == "walk" and leg["km"] >= engine.TINY_WALK_KM:
                assert kinds(leg["hazards"]) == ["rain"]


def test_failed_cell_uses_nearest_known_cell(monkeypatch):
    monkeypatch.setattr(engine, "WEATHER_CELL_DEG", 0.01)

    class HalfDown(FakeServices):
        def forecast(self, lat, lon):
            return None if lat > 3.14 else super().forecast(lat, lon)

    svc = HalfDown(wx=every_hour(**RAIN_HOUR))
    res, _ = run(prefs(**WALK_ONLY), svc, d=PAVILION)
    assert res["weather"]["known"] is True
    assert kinds(res["options"][0]["hazards"]) == ["rain"]


def test_plan_survives_services_that_raise():
    class Broken(FakeServices):
        def forecast(self, lat, lon):
            raise RuntimeError("boom")

        def air_quality(self, lat, lon):
            raise RuntimeError("boom")
    res, _ = run(svc=Broken())
    _assert_no_weather(res)


# ---- area summary and level ----
@pytest.mark.parametrize("wx, air, summary, level, area_kinds", [
    ({}, None, "Dry for your trip", "ok", []),
    ({14: {**RAIN_HOUR, **HOT}}, None, "Rain likely from about 2pm", "watch", ["rain", "heat"]),
    ({14: DOWNPOUR}, None, "Heavy rain likely around 2pm", "warning", ["downpour"]),
    ({14: {**STORM, **HOT}}, {14: 160}, "Thunderstorm likely around 2pm", "warning",
     ["storm", "haze", "heat"]),
    ({14: HOT}, {14: 160}, "Hazy: AQI 160", "warning", ["haze", "heat"]),
    ({14: HOT}, None, "Hot: feels like 37°C", "watch", ["heat"]),
    ({14: {"gust": 60, "uv": 9}}, None, "Windy: gusts up to 60 km/h", "watch", ["wind", "uv"]),
    ({14: {"uv": 9.2}}, None, "UV is very high (9)", "watch", ["uv"]),
    ({14: {**STORM, **HOT, "uv": 9, "gust": 60}}, {14: 120}, "Thunderstorm likely around 2pm",
     "warning", ["storm", "haze", "heat", "wind"]),
])
def test_summary_priority_and_area_hazards(wx, air, summary, level, area_kinds):
    res, _, _ = walk_only(wx, air=air)
    w = res["weather"]
    assert (w["summary"], w["level"], kinds(w["hazards"])) == (summary, level, area_kinds)
    assert len(w["hazards"]) <= 4


def test_area_window_is_top_option_trip():
    # a 4 km walk leaving 2:30pm runs past 3pm
    res, op, _ = walk_only({15: RAIN_HOUR}, d=PAVILION, depart=datetime(2026, 12, 5, 14, 30))
    assert op["arrive"] > "2026-12-05T15:00:00+08:00"
    assert res["weather"]["summary"] == "Rain likely from about 3pm"
    assert res["weather"]["raining"] is False  # not raining at the start
    assert res["weather"]["hazards"] == [{"kind": "rain", "level": "watch",
                                          "at": "2026-12-05T15:00:00+08:00",
                                          "text": "Rain likely around 3pm."}]
    res, _, _ = walk_only({17: RAIN_HOUR}, d=PAVILION, depart=datetime(2026, 12, 5, 14, 30))
    assert res["weather"]["summary"] == "Dry for your trip"


def test_raining_flag_is_start_at_departure():
    res, _, _ = walk_only({14: RAIN_HOUR})
    assert res["weather"]["raining"] is True
    res, _, _ = walk_only({14: RAIN_HOUR}, depart=datetime(2026, 12, 5, 16, 0))
    assert res["weather"]["raining"] is False
    # a moderate chance of a wet hour is "showers possible", and not "raining"
    res, op, _ = walk_only({14: {**RAIN_HOUR, "prob": 43}})
    assert res["weather"]["raining"] is False
    assert res["weather"]["summary"] == "Showers possible from about 2pm (43% chance)"
    assert all(h["text"].startswith("Showers possible (43%)")
               for leg in op["legs"] for h in leg["hazards"] if h["kind"] == "rain")


# ---- early-hours notice ----
def test_early_notice_uses_depart():
    now_msg = engine.NOTICE_EARLY
    then_msg = "Rapid KL trains run about 6am to midnight, so they may be closed then."
    closed = engine.NOTICE_TRAINS_CLOSED
    res, _ = run(prefs(depart=datetime(2026, 12, 6, 3, 0)))
    assert closed in res["notices"] and now_msg not in res["notices"]
    res, _ = run(prefs(depart=datetime(2026, 12, 6, 6, 0)))
    assert closed not in res["notices"] and then_msg not in res["notices"]
    res, _ = run(prefs(now=datetime(2026, 12, 5, 3, 0)))
    assert closed in res["notices"]
    res, _ = run(prefs(now=datetime(2026, 12, 5, 3, 0), depart=datetime(2026, 12, 5, 9, 0)))
    assert closed not in res["notices"] and now_msg not in res["notices"]


# ---- end to end with the Open-Meteo fixtures ----
def test_fixtures_end_to_end(monkeypatch):
    fixtures = {"api.open-meteo.com": json.loads((FIX / "forecast.json").read_text("utf-8")),
                "air-quality-api.open-meteo.com": json.loads((FIX / "air.json").read_text("utf-8"))}
    monkeypatch.setattr(services, "http_get_json",
                        lambda u, timeout=12: fixtures[u.split("/")[2]])
    monkeypatch.setattr(services, "route", lambda profile, a, b: None)
    monkeypatch.setattr(services, "measure_cover", lambda path: (0.0, []))
    services.clear_caches()
    try:
        res = engine.plan(*KL_SENTRAL, *NEAR,
                          prefs(**WALK_ONLY, depart=datetime(2026, 12, 5, 17, 55), bus=False),
                          services=services)
    finally:
        services.clear_caches()
    op = res["options"][0]
    leg = op["legs"][0]
    assert leg["start"] == "2026-12-05T17:55:00+08:00"
    # 5pm: downpour (code 65) and AQI 165; 6pm: thunderstorm with 56 km/h gusts
    assert kinds(leg["hazards"]) == ["downpour", "haze", "storm", "wind"]
    assert kinds(op["hazards"]) == ["downpour", "haze", "storm"]
    assert res["weather"]["summary"] == "Thunderstorm likely around 6pm"
    assert res["weather"]["level"] == "warning"
    assert op["weather_penalty"] > 0


def test_rain_summary_and_raining_follow_the_chance():
    from engine import _summary
    assert _summary({"rain": ("watch", kl_ts(11), 43)}) == "Showers possible from about 11am (43% chance)"
    assert _summary({"rain": ("watch", kl_ts(11), 70)}) == "Rain likely from about 11am"
