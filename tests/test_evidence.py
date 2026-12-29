from datetime import datetime, timedelta, timezone
import json

import pytest

from app.bearings import path
from app.forecast import build_forecast, path_score
from app.propagation import BANDS, build_live, build_solar, evidence_state, gather, status_of
from app.shared_data import (ALL_BANDS, DIRECT_BANDS, WSPR_TO_METRES, direct_bands_query, parse_direct_bands, parse_dsd,
                             parse_station_paths, parse_wwv, station_paths_query)
from app.solar import build_greyline
from tests.replay import FIXTURES, RECORDED, recorded_live, recorded_paths

NOW = RECORDED + timedelta(seconds=20)


@pytest.fixture
def live():
    return recorded_live(RECORDED)


def display(live, now=NOW, direct=None, paths=(), direct_at=None):
    ev = gather(live, direct, direct_at or (now if direct is not None else None), now)
    solar = build_solar(live, None, now)
    return build_live("IO92VU", "full", ev, list(paths), now, solar, build_greyline(52.85, -0.21, now, 2, ev["rows"]), now)


def test_band_identifiers():
    assert WSPR_TO_METRES == {1: 160, 3: 80, 5: 60, 7: 40, 10: 30, 14: 20, 18: 17, 21: 15, 24: 12, 28: 10}


def test_recorded_snapshot_is_read_correctly(live):
    d = display(live)
    bands = {b["band"]: b for b in d["bands"]}
    assert list(bands) == list(BANDS)
    assert (bands[80]["status"], bands[80]["score"], bands[80]["best"]["region"]) == ("strong", 69.7, "EU_SOUTH")
    # A strong European band must not lend its rating to the distant region.
    assert bands[80]["dx"]["region"] == "NA_WEST" and bands[80]["dx"]["status"] == "marginal"
    assert bands[40]["trend"] == "opening" and bands[160]["trend"] == "closing"
    assert bands[10]["status"] == "poor"
    assert d["openings"][0]["region"] == "EU_SOUTH" and d["openings"][0]["count"] == 409
    japan = next(r for r in d["regions"] if r["code"] == "JAPAN")
    assert japan["bands"] == [] and japan["bearing"] == 33


def test_matrix_adds_the_bands_the_summary_hides(live):
    live["matrix"] = [{"band": b, "region": "NEW_ZEALAND", "score": s, "trend_label": "STABLE", "confidence": "medium",
                       "paths_30": 9, "rbn_spots_30": 0, "latest": live["generated_at"], "evidence_sources": ["WSPR"],
                       "normal_score": None, "delta_vs_normal": None} for b, s in ((40, 39.5), (80, 31.0))]
    nz = next(r for r in display(live)["regions"] if r["code"] == "NEW_ZEALAND")
    assert [b["band"] for b in nz["bands"]] == [40, 80]


def test_unsupported_bands_are_never_invented(live):
    bands = {b["band"]: b for b in display(live)["bands"]}
    for b in (60, 30, 17, 12):
        assert bands[b]["status"] == "unavailable" and bands[b]["score"] is None and bands[b]["best"] is None


def test_silence_is_not_a_closed_band():
    assert status_of(0, 0, "stable", "low") == "none"
    assert status_of(5, 4, "stable", "low") == "poor"
    assert status_of(5, 4, "opening", "low") == "marginal"


def test_one_loud_station_is_not_a_strong_opening(live):
    ru = next(o for o in display(live)["openings"] if o["region"] == "RU_EU")
    assert ru["score"] == 60.9 and ru["confidence"] == "low" and ru["status"] == "moderate"


@pytest.mark.parametrize("minutes,state", [(1, "live"), (4, "live"), (6, "stale"), (170, "stale"), (181, "expired")])
def test_freshness_uses_evidence_time(live, minutes, state):
    now = RECORDED + timedelta(minutes=minutes)
    assert evidence_state(live, now)["state"] == state
    d = display(live, now)
    b80 = next(b for b in d["bands"] if b["band"] == 80)
    if state == "expired":
        assert b80["status"] == "unavailable" and not d["openings"]
    else:
        assert b80["stale"] == (state == "stale")
        assert all(o["stale"] == (state == "stale") for o in d["openings"])


@pytest.mark.parametrize("source", ["cached", "sqlite-fallback"])
def test_contestprop_fallback_data_is_stale(live, source):
    live["source"] = source
    assert evidence_state(live, NOW)["state"] == "stale"
    assert display(live)["outlook"]["direction"] == "unknown"


def test_no_contestprop_at_all():
    d = display(None)
    assert all(b["status"] == "unavailable" for b in d["bands"])
    assert all(i["value"] is None for i in d["solar"]["items"])
    assert d["greyline"]["upcoming"]  # geometry needs no feed


def cell(region, p30, p60, band=17, p90=-3.0, tx=20, rx=7):
    return {"band": band, "region": region, "p30": p30, "p60": p60, "tx": tx, "rx": rx, "p90": p90,
            "latest": int(NOW.timestamp()) - 300}


def test_direct_bands_scored_from_totals(live):
    d = display(live, direct=[cell("NA_EAST", 40, 50), cell(None, 44, 55)])
    b17 = next(b for b in d["bands"] if b["band"] == 17)
    assert b17["status"] == "strong" and b17["confidence"] == "high" and b17["trend"] == "opening"
    assert b17["wspr"] == 44 and b17["best"]["region"] == "NA_EAST"
    assert next(b for b in d["bands"] if b["band"] == 12)["status"] == "none"


def test_old_direct_spots_are_not_current(live):
    d = display(live, direct=[cell("NA_EAST", 0, 40, p90=-99), cell(None, 0, 40, p90=-99)])
    assert next(b for b in d["bands"] if b["band"] == 17)["status"] == "none"
    d = display(live, direct=[cell("NA_EAST", 40, 50), cell(None, 40, 50)], direct_at=NOW - timedelta(minutes=30))
    assert next(b for b in d["bands"] if b["band"] == 17)["stale"]


def test_home_square_never_takes_shared_bands_from_direct_data(live):
    d = display(live, direct=[cell("JAPAN", 90, 100, band=20), cell(None, 90, 100, band=20)])
    assert next(b for b in d["bands"] if b["band"] == 20)["score"] == 51.5
    assert next(r for r in d["regions"] if r["code"] == "JAPAN")["bands"] == []


def test_visitor_square_uses_wspr_on_every_band():
    cells = parse_direct_bands(json.loads((FIXTURES / "wspr_bands_fn31.json").read_text()))
    ev = gather(None, cells, NOW, NOW, ALL_BANDS)
    d = build_live("FN31PR", "wspr", ev, [], NOW, build_solar(None, None, NOW), build_greyline(41.7, -72.7, NOW, 2, ev["rows"]), NOW)
    bands = {b["band"]: b for b in d["bands"]}
    assert all(b["status"] != "unavailable" and b["rbn"] == 0 for b in bands.values())
    assert bands[40]["status"] == "strong" and bands[40]["wspr"] == 576  # includes unmapped places
    assert bands[80]["best"]["region"] == "NA_EAST" and bands[80]["best"]["near"]
    assert not next(r for r in d["regions"] if r["code"] == "JAPAN")["near"]
    assert d["notes"]["evidence"].startswith("WSPR only here")


def test_recorded_station_paths():
    paths = recorded_paths(RECORDED)
    assert len(paths) == 14
    tr = next(p for p in paths if p["tx"] == "TI4JWC")
    assert (tr["band"], tr["rx"], tr["region"]) == (40, "GB0PSC", "CARIBBEAN")  # Costa Rica sits in the shared Caribbean box
    for p in paths:  # our geometry agrees with the distance WSPR.live reports
        assert path(*p["from"], *p["to"])["distance_km"] == pytest.approx(p["distance_km"], rel=0.02)


def test_wspr_queries_are_bounded():
    a, b = direct_bands_query("IO92", DIRECT_BANDS), station_paths_query("IO92")
    assert "band IN (5,10,18,24)" in a and "WITH ROLLUP" in a and "LIMIT 150" in b
    assert "tx_lat>=52.0000" in a and "rx_lon<0.0000" in b


def test_direct_bands_parser():
    names = ["band", "region", "p30", "p60", "tx", "rx", "p90", "latest"]
    rows = [[18, "NA_EAST", 1, 2, 1, 1, -5, 9], [18, "OTHER", 1, 1, 1, 1, -9, 9], [18, "", 2, 3, 2, 2, -5, 9], [0, "", 2, 3, 2, 2, -5, 9]]
    out = parse_direct_bands({"meta": [{"name": n} for n in names], "data": rows})
    assert [(r["band"], r["region"], r["p30"]) for r in out] == [(17, "NA_EAST", 1), (17, None, 2)]


def test_noaa_bulletins():
    w = parse_wwv((FIXTURES / "wwv.txt").read_text())
    assert w == {"issued": "2026-12-29T06:05:00+00:00", "sfi": 105, "a_index": 6, "kp": 3.67}
    assert parse_dsd((FIXTURES / "dsd.txt").read_text()) == {"date": "2026-12-28", "ssn": 72, "sfi": 105}
    with pytest.raises(ValueError):
        parse_wwv("<html>error</html>")


def items(live, noaa=None, now=NOW):
    s = build_solar(live, noaa, now)
    return {i["key"]: i for i in s["items"]}, s


def test_solar_uses_observed_kp(live):
    by, s = items(live)
    assert by["kp"]["value"] == 3.67  # not the 1.67 forecast slot in kp_now
    assert by["a"]["state"] == by["ssn"]["state"] == "unavailable"
    assert by["wind"]["age_seconds"] > 600 and by["wind"]["source"]


def test_contestprop_placeholder_solar_values_are_rejected(live):
    live["solar"] = {"ts": None, "f107": 120.0, "kp": 2.0, "source": "bootstrap"}
    by, s = items(live)
    assert by["sfi"]["value"] is None and by["kp"]["value"] is None and s["kp"] is None


def test_wwv_fills_in_when_contestprop_is_down():
    by, _ = items(None, {"wwv": parse_wwv((FIXTURES / "wwv.txt").read_text())})
    assert by["kp"]["value"] == 3.67 and "WWV" in by["kp"]["source"] and by["wind"]["value"] is None


def test_missing_noaa_scales_are_not_reported_as_quiet(live):
    live["space_weather"]["partial_errors"] = ["Client error for url https://services.swpc.noaa.gov/products/noaa-scales.json"]
    assert items(live)[0]["blackout"]["value"] is None


def test_storm_and_blackout_warnings(live):
    live["solar"]["kp"] = 6.33
    live["space_weather"].update(r_scale=3, bz_gsm=-12)
    by, s = items(live)
    assert by["storm"]["value"] == "G2" and by["blackout"]["value"] == "R3"
    text = " ".join(i["text"] for i in s["impacts"])
    assert "Polar" in text and "blackout R3" in text and "southward" in text


def test_old_solar_data_gives_no_advice(live):
    by, s = items(live, now=NOW + timedelta(days=2))
    assert by["kp"]["state"] == "stale" and s["kp"] is None
    assert not any("Quiet" in i["text"] for i in s["impacts"])


# --- forecast ---

def forecast(now=NOW, rows=None, **kw):
    args = dict(history=None, learned={}, sfi=106.0, kp=2.0, kp_peak=2.0)
    return build_forecast("IO92VU", now, rows=rows or {}, **{**args, **kw})


def test_forecast_shape(live):
    f = forecast(rows=gather(live, None, None, NOW)["rows"])
    for hours, rows in f["windows"].items():
        for r in rows:
            assert r["predicted"] and 0 < r["lead_minutes"] <= int(hours) * 60
            assert r["confidence"] in ("low", "medium", "high") and "probability" not in r
            if r["end"]:
                assert r["duration_minutes"] > 0
    assert "not probabilities" in f["note"]


def test_open_paths_are_not_also_predicted(live):
    rows = gather(live, None, None, NOW)["rows"]
    already = {k for k, r in rows.items() if r["status"] in ("strong", "moderate")}
    predicted = {(r["band"], r["region"]) for r in forecast(rows=rows)["windows"]["12"]}
    assert already and not already & predicted


def test_low_bands_do_not_open_in_winter_daylight():
    noon = datetime(2026, 12, 29, 9, 30, tzinfo=timezone.utc)
    for r in forecast(noon)["windows"]["3"]:
        assert r["band"] <= 30, r


def test_model_follows_the_sun():
    night, day = (-30,) * 5, (30,) * 5
    for band in (160, 80, 60, 40):
        assert path_score(band, night, 5500, 53, 120, 2) > path_score(band, day, 5500, 53, 120, 2) + 20
    for band in (20, 17, 15, 12, 10):
        assert path_score(band, day, 5500, 53, 120, 2) > path_score(band, night, 5500, 53, 120, 2) + 20
    assert path_score(10, day, 5500, 53, 180, 2) > path_score(10, day, 5500, 53, 75, 2) + 30
    assert path_score(80, (-30, -30, 30, -30, -30), 9000, 53, 120, 2) < path_score(80, night, 9000, 53, 120, 2) - 20


def test_missing_solar_inputs_are_declared():
    assert forecast(sfi=None, kp=None)["inputs"]["assumed"] == ["solar flux", "Kp"]


def test_high_confidence_needs_recorded_days(live):
    rows = gather(live, None, None, NOW)["rows"]
    assert all(r["confidence"] != "high" for r in forecast(rows=rows)["windows"]["12"])
