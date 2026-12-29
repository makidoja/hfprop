from datetime import datetime, timezone

import pytest

from app.bearings import compass_point, path, point_along
from app.maidenhead import locator4_bounds, locator_to_latlon, normalise_locator4
from app.regions import REGION_CENTRES, REGIONS, region_from_latlon
from app.solar import elevation, greyline_windows, sun_events

HOME = locator_to_latlon("IO92VU")


def test_locator_centres():
    assert locator_to_latlon("IO92") == (52.5, -1.0)
    assert HOME == pytest.approx((52.854, -0.208), abs=0.001)
    assert locator_to_latlon("io92vu") == HOME
    assert locator4_bounds("IO92VU") == (52.0, 53.0, -2.0, 0.0)


@pytest.mark.parametrize("bad", ["", "IO", "IO9", "ZZ99", "IO92ZZ", "9292", "IO92VUXX"])
def test_bad_locators(bad):
    with pytest.raises(ValueError):
        normalise_locator4(bad)


@pytest.mark.parametrize("a,b,bearing,km", [
    ((51.5, -0.1), (40.7, -74.0), 288, 5570),     # London to New York
    ((51.5, -0.1), (35.7, 139.7), 31, 9560),      # London to Tokyo
    ((51.5, -0.1), (-33.9, 151.2), 61, 17000),    # London to Sydney
    ((0, 0), (0, 90), 90, 10007),
    ((0, 179), (0, -179), 90, 222),               # across the date line
])
def test_bearings_and_distances(a, b, bearing, km):
    p = path(*a, *b)
    assert p["bearing"] == pytest.approx(bearing, abs=1)
    assert p["distance_km"] == pytest.approx(km, rel=0.005)
    assert (p["bearing"] + 180) % 360 == p["lp_bearing"]
    assert p["distance_km"] + p["lp_distance_km"] == pytest.approx(40030, abs=2)


def test_compass_points_wrap():
    assert compass_point(359) == "N" and compass_point(348) == "NNW" and compass_point(45) == "NE"


def test_midpoint_is_equidistant():
    mid = point_along(*HOME, 36, 138, 0.5)
    assert path(*HOME, *mid)["distance_km"] == pytest.approx(path(*mid, 36, 138)["distance_km"], abs=2)
    assert mid[0] > 65  # the great circle to Japan runs over the Arctic


def test_every_region_centre_maps_to_itself():
    for r in REGIONS:
        assert region_from_latlon(*REGION_CENTRES[r]) == r
    assert region_from_latlon(36.6, 31.8) == "MIDDLE_EAST"  # southern Turkey, not North Africa
    assert region_from_latlon(-10.5, 105.6) == "AS_SE"  # Christmas Island
    assert region_from_latlon(-32, 116) == "AUSTRALIA"


def _utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_sun_position():
    # Overhead at the June solstice on the Tropic of Cancer at Greenwich solar noon.
    assert elevation(_utc(2026, 6, 21, 12, 2), 23.44, 0) == pytest.approx(90, abs=0.3)
    assert elevation(_utc(2026, 3, 20, 12, 7), 0, 0) == pytest.approx(90, abs=0.5)


@pytest.mark.parametrize("when,rise,sets", [
    (_utc(2026, 6, 21, 12), "03:43", "20:21"),    # published London times, UTC
    (_utc(2026, 12, 21, 12), "08:04", "15:53"),
])
def test_london_sunrise_sunset(when, rise, sets):
    e = sun_events(when, 51.507, -0.128)

    def mins(t): return int(t[-5:-3]) * 60 + int(t[-2:])
    assert abs(mins(e["sunrise"][11:16]) - mins(rise)) <= 2
    assert abs(mins(e["sunset"][11:16]) - mins(sets)) <= 2


def test_polar_day_and_night_have_no_events():
    summer = sun_events(_utc(2026, 6, 21, 12), 75, 20)
    winter = sun_events(_utc(2026, 12, 21, 12), 75, 20)
    assert summer["is_day"] and summer["sunset"] is None
    assert not winter["is_day"] and winter["sunrise"] is None


def test_far_east_station_uses_its_own_day():
    e = sun_events(_utc(2026, 12, 29, 6), *locator_to_latlon("RF70"))  # New Zealand
    assert datetime.fromisoformat(e["sunrise"]) < datetime.fromisoformat(e["sunset"])


def test_greyline_windows():
    now = _utc(2026, 12, 29, 6, 22)
    windows = greyline_windows(*HOME, now, 2.0)
    assert windows and all(w["distance_km"] >= 2500 for w in windows)
    assert all(datetime.fromisoformat(w["end"]) > now for w in windows)
    assert all(w["active"] == (datetime.fromisoformat(w["start"]) <= now) for w in windows)
    assert all(set(w["bands"]) <= {160, 80, 40} for w in windows)
    storm = greyline_windows(*HOME, now, 8.0)
    assert max(w["score"] for w in storm) < max(w["score"] for w in windows)
