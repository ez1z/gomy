import io
import zipfile
from datetime import datetime

import pytest

import bus
import engine

KL = engine.KL_TZ
# A straight east-west line of stops 1 km apart near KL Sentral.
STOPS = [("S%d" % i, "Stop %d" % i, 3.134, 101.686 + 0.009 * i) for i in range(6)]


def gtfs_zip(extra=None, stop_times=None, calendar=None):
    files = {
        "agency.txt": "agency_id,agency_name\nA,Rapid KL\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n"
        + "".join(f"{i},{n},{la},{lo}\n" for i, n, la, lo in STOPS),
        "routes.txt": "route_id,route_short_name,route_long_name,route_color\n"
        "R1,T100,KL Sentral - Bangsar,E11D48\nR2,T200,Slow loop,\n",
        "trips.txt": "route_id,service_id,trip_id\n"
        "R1,WK,t1\nR1,WK,t2\nR1,SAT,t3\nR2,WK,slow\nR1,WK,back\n",
        "calendar.txt": calendar or (
            "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
            "start_date,end_date\nWK,1,1,1,1,1,0,0,20260101,20271231\n"
            "SAT,0,0,0,0,0,1,0,20260101,20271231\n"),
    }
    rows = stop_times or (
        # t1 07:00, t2 07:20 along S0..S5, 3 min per stop; S2 has no time (interpolated)
        [("t1", i, f"07:{i * 3:02d}:00" if i != 2 else "") for i in range(6)]
        + [("t2", i, f"07:{20 + i * 3:02d}:00") for i in range(6)]
        + [("t3", i, f"09:{i * 3:02d}:00") for i in range(6)]
        # slow route: 10 min per stop
        + [("slow", i, f"07:{i * 10:02d}:00") for i in range(6)]
        # opposite direction
        + [("back", 5 - i, f"08:{i * 3:02d}:00") for i in range(6)]
    )
    files["stop_times.txt"] = "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" + "".join(
        f"{t},{tm},{tm},S{s},{k}\n" for k, (t, s, tm) in enumerate(rows))
    files.update(extra or {})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return buf.getvalue()


def ts(day, hour, minute=0):
    return int(datetime(2026, 12, day, hour, minute, tzinfo=KL).timestamp())


@pytest.fixture
def feed():
    return bus.load_feed(gtfs_zip(), "rapid-bus-kl", "Rapid KL")


def test_load_patterns_and_interpolation(feed):
    pats = [p for p in feed.patterns if feed.routes[p["route"]]["short"] == "T100"]
    # forward (t1, t2, t3 share a pattern) and backward
    assert len(pats) == 2
    fwd = next(p for p in pats if feed.stops[p["stops"][0]][0] == "S0")
    assert fwd["offsets"] == [0, 3, 6, 9, 12, 15]
    assert fwd["starts"] == {"WK": [7 * 3600, 7 * 3600 + 1200], "SAT": [9 * 3600]}
    assert feed.routes["R1"]["color"] == "#E11D48"
    assert feed.routes["R2"]["color"].startswith("#")


def test_ride_uses_next_weekday_departure(feed):
    # Monday 7 Dec 2026, 06:58: walk to S0 (~0 km), next bus 07:00
    o, d = (3.134, 101.686), (3.134, 101.686 + 0.009 * 4)
    [best, *_] = bus.rides(o, d, ts(7, 6, 58), feeds=[feed])
    assert best["route"] == "T100" and best["operator"] == "Rapid KL"
    assert best["from_stop"] == "Stop 0" and best["to_stop"] == "Stop 4"
    assert best["ride_min"] == 12 and best["n_stops"] == 4
    assert datetime.fromtimestamp(best["board_ts"], KL).strftime("%H:%M") == "07:00"
    assert best["fare_estimated"] is True and best["fare"] is None
    assert len(best["path"]) == 5
    # the next bus is listed too, so a long walk can still catch a later one
    assert [datetime.fromtimestamp(t, KL).strftime("%H:%M") for t in best["board_options"]] == [
        "07:00", "07:20"]
    # the slow route is offered after the fast one
    routes = [r["route"] for r in bus.rides(o, d, ts(7, 6, 58), feeds=[feed])]
    assert routes[0] == "T100" and "T200" in routes


def test_ride_respects_service_days_and_max_wait(feed):
    o, d = (3.134, 101.686), (3.134, 101.686 + 0.009 * 4)
    # Saturday 12 Dec at 08:50: only the 09:00 Saturday trip runs
    [r] = [x for x in bus.rides(o, d, ts(12, 8, 50), feeds=[feed]) if x["route"] == "T100"]
    assert datetime.fromtimestamp(r["board_ts"], KL).strftime("%H:%M") == "09:00"
    # Sunday: nothing runs
    assert bus.rides(o, d, ts(13, 8, 50), feeds=[feed]) == []
    # Monday 03:00: first bus is 4 h away, longer than the wait limit
    assert bus.rides(o, d, ts(7, 3, 0), feeds=[feed]) == []


def test_direction_matters(feed):
    # S4 -> S0 only uses the "back" trip at 08:xx
    o, d = (3.134, 101.686 + 0.009 * 4), (3.134, 101.686)
    rides = bus.rides(o, d, ts(7, 7, 55), feeds=[feed])
    assert [r["route"] for r in rides] == ["T100"]
    assert datetime.fromtimestamp(rides[0]["board_ts"], KL).strftime("%H:%M") == "08:03"


def test_frequencies_and_fares():
    extra = {
        "frequencies.txt": "trip_id,start_time,end_time,headway_secs\nt1,06:00:00,08:00:00,600\n",
        "fare_attributes.txt": "fare_id,price,currency_type\nF1,1.50,MYR\n",
        "fare_rules.txt": "fare_id,route_id\nF1,R1\n",
    }
    feed = bus.load_feed(gtfs_zip(extra), "x", "X")
    fwd = next(p for p in feed.patterns if p["route"] == "R1" and feed.stops[p["stops"][0]][0] == "S0")
    assert fwd["starts"]["WK"][:3] == [6 * 3600, 6 * 3600 + 600, 6 * 3600 + 1200]
    assert feed.fare("R1") == (1.5, False)
    assert feed.fare("R2") == (None, True)


def test_feeds_for_only_picks_feeds_in_the_area(monkeypatch):
    started = []
    monkeypatch.setattr(bus, "start_background_load", lambda ids: started.append(list(ids)))
    monkeypatch.setattr(bus, "_feeds", {})
    monkeypatch.setattr(bus, "_status", {})
    monkeypatch.setattr(bus, "_failures", {})
    monkeypatch.setattr(bus, "_next_retry", {})
    assert bus.feeds_for([(3.14, 101.69)]) == []
    assert started == [["rapid-bus-kl", "rapid-bus-mrtfeeder"]]
    started.clear()
    bus.feeds_for([(5.41, 100.33)])  # George Town
    assert started == [["rapid-bus-penang"]]


def test_load_marks_failed_without_network(monkeypatch, tmp_path):
    monkeypatch.setattr(bus, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(bus, "_status", {})
    monkeypatch.setattr(bus, "_feeds", {})
    monkeypatch.setattr(bus, "_failures", {})
    monkeypatch.setattr(bus, "_next_retry", {})

    def boom(*a, **k):
        raise OSError("offline")

    monkeypatch.setattr(bus.urllib.request, "urlopen", boom)
    bus.load("mybas-johor")
    assert bus.status()["mybas-johor"] == "failed"


def test_load_uses_cached_zip(monkeypatch, tmp_path):
    monkeypatch.setattr(bus, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(bus, "_status", {})
    monkeypatch.setattr(bus, "_feeds", {})
    monkeypatch.setattr(bus, "_failures", {})
    monkeypatch.setattr(bus, "_next_retry", {})
    (tmp_path / "rapid-bus-kl.zip").write_bytes(gtfs_zip())
    monkeypatch.setattr(bus.urllib.request, "urlopen", lambda *a, **k: 1 / 0)
    bus.load("rapid-bus-kl")
    assert bus.status()["rapid-bus-kl"] == "ready"
    assert bus._feeds["rapid-bus-kl"].operator == "Rapid KL"


def test_failed_feed_retries_after_backoff(monkeypatch, tmp_path):
    monkeypatch.setattr(bus, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(bus, "_status", {})
    monkeypatch.setattr(bus, "_feeds", {})
    monkeypatch.setattr(bus, "_failures", {})
    monkeypatch.setattr(bus, "_next_retry", {})
    now = [100.0]
    monkeypatch.setattr(bus, "_clock", lambda: now[0])
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self):
            return gtfs_zip()

    def urlopen(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("temporary failure")
        return Response()

    monkeypatch.setattr(bus.urllib.request, "urlopen", urlopen)
    bus.load("rapid-bus-kl")
    assert bus.status()["rapid-bus-kl"] == "failed"
    now[0] += bus.RETRY_BASE_S + 1
    bus.load("rapid-bus-kl")
    assert bus.status()["rapid-bus-kl"] == "ready"
    assert len(calls) == 2
    assert bus._failures == {} and bus._next_retry == {}


def test_failed_feed_is_not_retried_before_backoff(monkeypatch, tmp_path):
    monkeypatch.setattr(bus, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(bus, "_status", {})
    monkeypatch.setattr(bus, "_feeds", {})
    monkeypatch.setattr(bus, "_failures", {})
    monkeypatch.setattr(bus, "_next_retry", {})
    monkeypatch.setattr(bus, "_clock", lambda: 100.0)
    calls = []

    def urlopen(*args, **kwargs):
        calls.append(1)
        raise OSError("offline")

    monkeypatch.setattr(bus.urllib.request, "urlopen", urlopen)
    bus.load("rapid-bus-kl")
    bus.load("rapid-bus-kl")
    assert bus.status()["rapid-bus-kl"] == "failed"
    assert len(calls) == 1


def test_retry_delay_grows_and_caps():
    assert bus._retry_delay(1) == bus.RETRY_BASE_S
    assert bus._retry_delay(2) == bus.RETRY_BASE_S * bus.RETRY_FACTOR
    assert bus._retry_delay(7) == bus.RETRY_MAX_S
    assert bus._retry_delay(20) == bus.RETRY_MAX_S


# ---- planner integration ----

def fake_ride(o_stop, d_stop, wait=4, ride=10, fare=None, route="T789"):
    return {"operator": "Rapid KL", "feed": "rapid-bus-kl", "route": route,
            "route_long": "KL Sentral - Pavilion", "color": "#E11D48",
            "from_stop": "Stop A", "to_stop": "Stop B", "from": list(o_stop), "to": list(d_stop),
            "path": [list(o_stop), [o_stop[0], d_stop[1]], list(d_stop)], "n_stops": 6,
            "board_ts": 0, "board_after_min": 20, "wait_min": wait, "ride_min": ride, "fare": fare,
            "fare_estimated": fare is None, "total": 0}


class BusServices:
    def __new__(cls, rides, **kw):
        import test_engine
        svc = test_engine.FakeServices(**kw)
        svc.bus_calls = []

        def bus_rides(o, d, depart_ts, access, limit):
            svc.bus_calls.append((o, d, depart_ts, access, limit))
            # timetabled departures are given as minutes after the trip starts
            return [{**r, "board_ts": depart_ts + 60 * r["board_after_min"]} for r in rides]
        svc.bus_rides = bus_rides
        return svc


def bus_plan(rides, **prefs):
    import test_engine
    svc = BusServices(rides)
    res = engine.plan(*test_engine.KL_SENTRAL, *test_engine.PAVILION,
                      test_engine.prefs(**prefs), services=svc)
    return res, svc


def test_bus_option_in_plan():
    import test_engine
    o, d = test_engine.KL_SENTRAL, test_engine.PAVILION
    ride = fake_ride((o[0] + 0.001, o[1]), (d[0] - 0.001, d[1]), wait=3, ride=12)
    res, svc = bus_plan([ride], train=False, ehail=False)
    names = [op["name"] for op in res["options"]]
    assert "Bus T789 + Walk" in names
    op = next(op for op in res["options"] if op["name"] == "Bus T789 + Walk")
    walk1, b, walk2 = op["legs"]
    assert (walk1["mode"], b["mode"], walk2["mode"]) == ("walk", "bus", "walk")
    # the wait runs from when the routed walk reaches the stop to the timetabled bus
    assert b["wait_min"] == 20 - walk1["min"] and b["ride_min"] == 12
    assert b["min"] == b["wait_min"] + 12
    assert b["board_at"].endswith("+08:00")
    assert b["rm"] == [1.0, 3.0] and b["fare_estimated"] is True
    assert op["cost"] == [1.0, 3.0]
    assert b["segments"][0]["line"] == "T789"
    assert walk1["routed"] and walk2["routed"]
    assert svc.bus_calls[0][3] == engine.BUS_MAX_ACCESS_KM


def test_bus_fare_from_feed_and_bus_toggle():
    import test_engine
    o, d = test_engine.KL_SENTRAL, test_engine.PAVILION
    ride = fake_ride((o[0] + 0.001, o[1]), (d[0] - 0.001, d[1]), fare=1.5)
    res, _ = bus_plan([ride], train=False, ehail=False)
    op = next(op for op in res["options"] if op["name"].startswith("Bus"))
    assert op["cost"] == [1.5, 1.5] and op["legs"][1]["fare_estimated"] is False
    res, svc = bus_plan([ride], train=False, ehail=False, bus=False, walk="lots")
    buses = [op for op in res["options"] if op["name"].startswith("Bus")]
    # with every other way off the walk breaks the settings, so the bus comes back marked
    assert buses and all("Uses a bus, which you turned off" in op["breaks"] for op in buses)
    res, svc = bus_plan([ride], bus=False)
    assert not any(op["name"].startswith("Bus") for op in res["options"])
    assert svc.bus_calls == []


def test_mobility_limits_bus_stop_walk():
    _, svc = bus_plan([], mobility=True)
    assert svc.bus_calls[0][3] == engine.MOBILITY_WALK_CAP


def test_bus_seam_failure_is_ignored():
    import test_engine
    svc = test_engine.FakeServices()

    def boom(*a):
        raise RuntimeError("feed broken")
    svc.bus_rides = boom
    res = engine.plan(*test_engine.KL_SENTRAL, *test_engine.PAVILION, test_engine.prefs(),
                      services=svc)
    assert res["options"]


def test_missed_bus_is_dropped():
    import test_engine
    o, d = test_engine.KL_SENTRAL, test_engine.PAVILION
    far = (o[0] + 0.008, o[1])   # about 1 km away: the walk takes longer than 2 minutes
    ride = {**fake_ride(far, (d[0] - 0.001, d[1])), "board_after_min": 2}
    res, _ = bus_plan([ride], train=False, ehail=False, walk="lots")
    assert not any(op["name"].startswith("Bus") for op in res["options"])


def test_stop_codes_are_dropped():
    assert bus.stop_display_name("KL1082 SK METHODIST") == "SK METHODIST"
    assert bus.stop_display_name("PJ475 Masjid Jamek") == "Masjid Jamek"
    assert bus.stop_display_name("KL Sentral") == "KL Sentral"
    assert bus.stop_display_name("MRT Cochrane") == "MRT Cochrane"
    assert bus.stop_display_name("(m) KL1107 Dewan Tunku Canselor UM") == "Dewan Tunku Canselor UM"
    assert bus.stop_display_name("(M) Taman Tun") == "Taman Tun"
    assert bus.stop_display_name("(m)KL1107 Dewan Tunku Canselor UM") == "Dewan Tunku Canselor UM"
    assert bus.stop_display_name("Kompleks (MRT) Sentral") == "Kompleks (MRT) Sentral"


def test_area_state(monkeypatch):
    monkeypatch.setattr(bus, "_status", {"rapid-bus-kl": "ready", "rapid-bus-mrtfeeder": "loading",
                                         "rapid-bus-penang": "failed", "mybas-kuching": "ready"})
    monkeypatch.setattr(bus, "_failures", {})
    monkeypatch.setattr(bus, "_next_retry", {})
    assert bus.area_state([(3.14, 101.69)]) == "loading"
    assert bus.area_state([(5.41, 100.33)]) == "failed"
    assert bus.area_state([(1.55, 110.36)]) == "ready"
    assert bus.area_state([(5.98, 116.07)]) is None   # Kota Kinabalu: no open bus feed
    bus._status["rapid-bus-mrtfeeder"] = "ready"
    assert bus.area_state([(3.14, 101.69)]) == "ready"


def test_bus_notices():
    import test_engine
    for state, notice in (("loading", engine.NOTICE_BUS_LOADING), ("failed", engine.NOTICE_BUS_FAILED)):
        svc = BusServices([])
        svc.bus_area_state = lambda pts, s=state: s
        res = engine.plan(*test_engine.KL_SENTRAL, *test_engine.PAVILION, test_engine.prefs(),
                          services=svc)
        assert notice in res["notices"]
        assert res["bus_loading"] is (state == "loading")  # the app asks again while loading
    svc = BusServices([])
    svc.bus_area_state = lambda pts: "ready"
    res = engine.plan(*test_engine.KL_SENTRAL, *test_engine.PAVILION, test_engine.prefs(bus=False),
                      services=svc)
    assert engine.NOTICE_BUS_LOADING not in res["notices"]
    assert res["bus_loading"] is False


def test_missed_bus_takes_the_next_one():
    import test_engine
    o, d = test_engine.KL_SENTRAL, test_engine.PAVILION
    ride = fake_ride((o[0] + 0.004, o[1]), (d[0] - 0.001, d[1]), wait=0, ride=12)
    ride["board_after_min"] = 0  # leaves at once: the walk to the stop misses it

    svc = BusServices([ride])
    base = svc.bus_rides

    def with_later(o_, d_, ts, access, limit):
        out = base(o_, d_, ts, access, limit)
        for r in out:
            r["board_options"] = [r["board_ts"], r["board_ts"] + 600, r["board_ts"] + 1200]
        return out
    svc.bus_rides = with_later
    res = engine.plan(*o, *d, test_engine.prefs(train=False, ehail=False), services=svc)
    op = next(op for op in res["options"] if op["name"].startswith("Bus"))
    walk1, b, _ = op["legs"]
    assert b["wait_min"] == 10 - walk1["min"]


def test_wait_ready_returns_when_loaded(monkeypatch):
    monkeypatch.setattr(bus, "feeds_for", lambda pts: [])
    states = iter(["loading", "loading", "ready"])
    monkeypatch.setattr(bus, "area_state", lambda pts: next(states, "ready"))
    monkeypatch.setattr(bus.time, "sleep", lambda s: None)
    bus.wait_ready([(3.14, 101.69)], timeout_s=5)


def test_wait_ready_gives_up(monkeypatch):
    monkeypatch.setattr(bus, "feeds_for", lambda pts: [])
    monkeypatch.setattr(bus, "area_state", lambda pts: "loading")
    t = iter(range(100))
    monkeypatch.setattr(bus, "_clock", lambda: next(t))
    monkeypatch.setattr(bus.time, "sleep", lambda s: None)
    bus.wait_ready([(3.14, 101.69)], timeout_s=3)


# ---- feeder buses to a station that is walkable but far ----
UM_CENTRAL = (3.1213, 101.6537)   # about 1.5 km from Universiti station
APU = (3.0557071, 101.7009925)


def feeder_services():
    import test_engine
    svc = test_engine.FakeServices()
    svc.bus_calls = []

    def bus_rides(a, b, depart_ts, access, limit):
        svc.bus_calls.append((a, b))
        if engine.haversine_km(a, b) > 5:
            return []  # no direct bus across town, only feeders to a station
        # a quick bus from near a to near b, leaving soon
        ride = fake_ride((a[0] + 0.002, a[1]), (b[0] + 0.001, b[1]), wait=3, ride=6, fare=1.0)
        return [{**ride, "board_ts": depart_ts + 60 * 12}]
    svc.bus_rides = bus_rides
    return svc


def feeder_plan(**kw):
    import test_engine
    return engine.plan(*UM_CENTRAL, *APU, test_engine.prefs(**kw), services=feeder_services())


def test_feeder_bus_offered_where_the_station_walk_is_long():
    res = feeder_plan(walk="lots", ehail=False)
    names = [op["name"] for op in res["options"]]
    assert any(n.startswith("Bus T789 + Train") for n in names), names


def test_feeder_bus_shown_beside_the_long_walk():
    res = feeder_plan(walk="lots", ehail=False)
    starts = {(op["legs"][0]["mode"], op["legs"][1]["mode"]) for op in res["options"]}
    assert ("walk", "train") in starts and ("walk", "bus") in starts


def test_option_that_breaks_settings_ranks_lower():
    base = {"minutes": 40, "cost": [3, 5], "walk_km": 1.0, "legs": [{"mode": "walk"}, {"mode": "train"}]}
    worse = {**base, "breaks": ["1.9 km walk to a stop or station"]}
    assert engine.score(worse, "mix") == engine.score(base, "mix") + engine.BREAK_PENALTY_MIN


def test_feeder_bus_a_long_walk_away_is_dropped():
    walk = {"mode": "walk", "min": 25, "km": 2.0}
    bus_leg = {"mode": "bus", "min": 12, "ride_min": 6}
    train = {"mode": "train", "min": 20}
    assert engine._pointless_feeder({"legs": [walk, bus_leg, {"mode": "walk", "min": 3}, train]})
    assert not engine._pointless_feeder({"legs": [{**walk, "min": 5}, bus_leg, train]})
    # a 12 minute walk to a 6 minute bus still saves walking to the station
    assert not engine._pointless_feeder({"legs": [{**walk, "min": 12}, bus_leg, train]})
    # a bus all the way is not a feeder
    assert not engine._pointless_feeder({"legs": [walk, bus_leg, {"mode": "walk", "min": 3}]})


def test_near_lists_routes_and_days(feed):
    # Sunday 6 Dec 2026: the coming week holds Mon-Fri (WK) and Sat (SAT) for T100
    out = bus.near((3.134, 101.686), 0.3, day=datetime(2026, 12, 6, 7, 30, tzinfo=KL), feeds=[feed])
    assert out[0]["stop"] == "Stop 0" and out[0]["km"] == 0
    t100 = next(r for r in out[0]["routes"] if r["route"] == "T100")
    assert t100["days"] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def test_buses_near_endpoint(client):
    r = client.get("/api/buses/near", params={"lat": 3.121, "lon": 101.654})
    assert r.status_code == 200 and "stops" in r.json()
    assert client.get("/api/buses/near", params={"lat": 3.121, "lon": 101.654, "km": 5}).status_code == 422


def test_route_patterns(feed, monkeypatch):
    monkeypatch.setattr(bus, "feeds_for", lambda pts: [feed])
    out = bus.route_patterns("T100", (3.134, 101.686), day=datetime(2026, 12, 7, tzinfo=KL))
    fwd = next(p for p in out if p["stops"][0].startswith("Stop 0"))
    assert fwd["trips_today"] == 2 and fwd["first"] == "07:00" and fwd["last"] == "07:20"


def test_stop_next_door_beats_a_walk_to_save_a_minute():
    # Same route: one pattern calls at A (the origin) then B (0.4 km on), the other starts
    # at B and reaches C two minutes sooner. A 6-minute walk to save 2 is not worth it.
    stops = {"A": (3.134, 101.686), "B": (3.134, 101.6896), "C": (3.134, 101.704)}
    files = {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n"
        + "".join(f"{k},Stop {k},{la},{lo}\n" for k, (la, lo) in stops.items()),
        "routes.txt": "route_id,route_short_name,route_long_name,route_color\nR1,T1,Loop,\n",
        "trips.txt": "route_id,service_id,trip_id\nR1,WK,a\nR1,WK,b\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
        "start_date,end_date\nWK,1,1,1,1,1,1,1,20260101,20271231\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "a,07:10:00,07:10:00,A,1\na,07:12:00,07:12:00,B,2\na,07:16:00,07:16:00,C,3\n"
        "b,07:10:00,07:10:00,B,1\nb,07:14:00,07:14:00,C,2\n",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    feed = bus.load_feed(buf.getvalue(), "x", "X")
    [ride] = bus.rides(stops["A"], stops["C"], ts(7, 7, 0), feeds=[feed])
    assert ride["from_stop"] == "Stop A" and "_weighted" not in ride


def test_far_end_bus_is_looked_up_for_when_you_reach_the_station():
    # A slow bus from UM to the station: the bus at the APU end is looked up for when that
    # bus and the train really get there, not for when a car would have, so its wait holds.
    import test_engine
    svc = test_engine.FakeServices()
    calls = []

    def bus_rides(a, b, depart_ts, access, limit):
        calls.append((a, b, depart_ts))
        if engine.haversine_km(a, b) > 5:
            return []
        ride = fake_ride((a[0] + 0.002, a[1]), (b[0] + 0.001, b[1]), wait=3, ride=60, fare=1.0)
        return [{**ride, "board_ts": depart_ts + 60 * 3}]
    svc.bus_rides = bus_rides
    res = engine.plan(*UM_CENTRAL, *APU, test_engine.prefs(walk="lots", ehail=False), services=svc)
    start = min(t for _, _, t in calls)
    far = {tuple(a): [] for a, b, t in calls if tuple(b) == APU and engine.haversine_km(a, UM_CENTRAL) > 5}
    for a, b, t in calls:
        if tuple(a) in far:
            far[tuple(a)].append((t - start) // 60)
    # starting with the hour-long bus reaches each station well over 90 minutes in
    assert far and all(max(ts) >= 90 for ts in far.values()), far


def test_far_end_bus_looked_up_again_when_the_listed_ones_are_missed():
    import test_engine
    svc = test_engine.FakeServices()

    def bus_rides(a, b, depart_ts, access, limit):
        if engine.haversine_km(a, b) > 5:
            return []
        ride = fake_ride((a[0] + 0.002, a[1]), (b[0] + 0.001, b[1]), wait=3, ride=6, fare=1.0)
        if engine.haversine_km(b, APU) < 0.01 and limit == engine.FEEDER_RIDES:
            # the first lookup lists only buses that leave before the train gets in
            return [{**ride, "board_ts": depart_ts - 600, "board_options": [depart_ts - 600]}]
        return [{**ride, "board_ts": depart_ts + 300, "board_options": [depart_ts + 300]}]
    svc.bus_rides = bus_rides
    res = engine.plan(*UM_CENTRAL, *APU, test_engine.prefs(walk="lots", ehail=False), services=svc)
    modes = [[l["mode"] for l in op["legs"]] for op in res["options"]]
    assert any(m[-2:] == ["bus", "walk"] and "train" in m for m in modes), modes


def test_spare_train_trip_kept_when_the_best_misses_its_bus():
    import test_engine
    svc = test_engine.FakeServices()

    def bus_rides(a, b, depart_ts, access, limit):
        if engine.haversine_km(a, b) > 5:
            return []
        good = fake_ride((a[0] + 0.002, a[1]), (b[0] + 0.001, b[1]), wait=8, ride=6, fare=1.0)
        # the quickest-looking bus has no departure left to catch, a slower one does
        bad = {**good, "route": "T999", "wait_min": 0, "board_options": []}
        return [{**bad, "board_ts": depart_ts}, {**good, "board_ts": depart_ts + 60 * 15}][:limit]
    svc.bus_rides = bus_rides
    res = engine.plan(*UM_CENTRAL, *APU, test_engine.prefs(walk="some", ehail=False), services=svc)
    names = [op["name"] for op in res["options"]]
    assert any(n.startswith("Bus T789 + Train") for n in names), names


def test_turned_off_grab_ranks_after_a_longer_walk():
    res = feeder_plan(walk="little", ehail=False)
    first = res["options"][0]
    assert res["notices"] and all(l["mode"] != "ehail" for l in first["legs"]), \
        [op["name"] for op in res["options"]]
