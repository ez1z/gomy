import re

from engine import (
    RAIL_FARE_BASE,
    RAIL_FARE_MAX,
    get_rail,
    haversine_km,
    nearest_stations,
    parse_gtfs_time,
    path_length_km,
    rail_fare,
    rail_route,
)


def find(name):
    return [s for s in get_rail().stations.values() if s["name"] == name]


def test_parse_gtfs_time_unpadded_and_over_24h():
    assert parse_gtfs_time("6:00:00") == 21600
    assert parse_gtfs_time("06:01:08") == 21668
    assert parse_gtfs_time("24:30:15") == 24 * 3600 + 30 * 60 + 15
    assert parse_gtfs_time("25:00:00") == 90000
    assert parse_gtfs_time(" 7:01:08 ") == 25268


def test_rail_loaded_with_stripped_names():
    rail = get_rail()
    assert len(rail.stations) > 150
    assert not any("REDONE" in s["name"].upper() for s in rail.stations.values())
    assert all(s["name"] == s["name"].strip() for s in rail.stations.values())
    assert get_rail() is rail  # cached


def test_kl_sentral_to_bukit_bintang_single_segment():
    r = rail_route("KJ15", "MR6")
    assert r is not None
    assert len(r["segments"]) >= 1
    assert 10 <= r["min"] <= 35
    seg = r["segments"][0]
    assert re.fullmatch(r"#[0-9A-F]{6}", seg["color"])
    assert seg["line"].endswith(" Line")
    assert len(seg["path"]) >= 2
    assert all(len(p) == 2 and 2.5 < p[0] < 3.6 for p in seg["path"])  # [lat, lon]
    assert r["km"] > 0 and r["fare"] >= RAIL_FARE_BASE


def test_two_line_trip_has_different_colours():
    r = rail_route("MR6", "KJ9")
    assert r is not None
    assert len(r["segments"]) >= 2
    colours = [s["color"] for s in r["segments"]]
    assert len(set(colours)) >= 2


def test_same_station_unknown_and_interchange_pairs_return_none():
    assert rail_route("KJ15", "KJ15") is None
    assert rail_route("KJ15", "NOPE") is None
    assert rail_route("KJ15", "MR1") is None
    assert rail_route("AG7", "SP7") is None


def test_origin_partner_boards_without_transfer_penalty():
    rail = get_rail()
    r = rail_route("KJ15", "MR6")
    assert r["segments"][0]["from"] == "KL SENTRAL"
    n = len(r["segments"])
    # recompute ride minutes along the monorail when it is the (only) segment
    if n == 1 and r["segments"][0]["line"] == "KL Monorail Line":
        ride, stop = 0.0, "MR1"
        while stop != "MR6":
            to, _, m, _ = next(e for e in rail.edges[stop] if e[1] == "MR" and int(e[0][2:]) == int(stop[2:]) + 1)
            ride, stop = ride + m, to
        assert r["min"] == round(5 + ride + 4 * (n - 1))
    else:
        assert r["min"] >= 5 + 4 * (n - 1)
    assert rail_route("KJ15", "KJ14")["min"] < 5 + 4 + 10  # no phantom transfer


def test_fare_floor_and_cap():
    assert rail_fare(0) == RAIL_FARE_BASE
    assert rail_fare(1000) == RAIL_FARE_MAX
    assert rail_fare(10) == round(1.2 + 0.13 * 10, 1)


def test_nearest_stations_near_klcc():
    res = nearest_stations(3.1579, 101.7123, k=3)
    assert len(res) == 3
    assert any(s["name"] == "KLCC" for s in res)
    names = [s["name"].upper() for s in res]
    assert len(set(names)) == 3
    for s in res:
        assert {"stop_id", "name", "lat", "lon", "est_km"} <= set(s)
    assert res == sorted(res, key=lambda s: s["est_km"])


def test_helpers():
    assert haversine_km((3.0, 101.0), (3.0, 101.0)) == 0
    assert abs(haversine_km((3.0, 101.0), (4.0, 101.0)) - 111.19) < 0.5
    assert path_length_km([]) == 0
    assert path_length_km([[3.0, 101.0], [4.0, 101.0]]) > 100


def test_interchange_links():
    rail = get_rail()
    assert "MR1" in {t for t, _ in rail.links["KJ15"]}
    assert "KG16" in {t for t, _ in rail.links["KJ14"]}
    assert "KJ13" in {t for t, _ in rail.links["AG7"]}
    assert "PY21" not in {t for t, _ in rail.links["KJ10"]}
