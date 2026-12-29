"""Demonstration feeds, enabled with HFPROP_DEMO=1.

Everything here is invented by a formula and shaped like the real upstream responses, so the
display can be tried without a VPS. The page shows a permanent demonstration banner, no
upstream request is made and nothing is written to the pattern database.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
import random

from .bearings import path, point_along
from .forecast import path_score
from .maidenhead import locator_to_latlon
from .regions import REGION_CENTRES, REGIONS
from .shared_data import CONTESTPROP_BANDS, DIRECT_BANDS
from .solar import elevation

SFI, KP = 142.0, 2.33


def _cell(square: str, band: int, region: str, now: datetime) -> tuple[float, str]:
    lat, lon = locator_to_latlon(square)
    rlat, rlon = REGION_CENTRES[region]
    geo = path(lat, lon, rlat, rlon)

    def at(t: datetime) -> float:
        sun = tuple(elevation(t, *point_along(lat, lon, rlat, rlon, f)) for f in (0, 0.25, 0.5, 0.75, 1))
        return path_score(band, sun, geo["distance_km"],
                          max(abs(lat), abs(rlat)), SFI, KP)
    rng = random.Random(f"{band}{region}{now:%Y%m%d%H}")
    base = at(now)
    score = max(0.0, min(97.0, (base - 38) * 1.7 + rng.uniform(-14, 14)))
    slope = at(now + timedelta(minutes=30)) - at(now - timedelta(minutes=30))
    return score, "OPENING" if slope > 3 else "CLOSING" if slope < -3 else "STABLE"


async def _live(square: str) -> dict:
    now = datetime.now(timezone.utc)
    rows = []
    for band in CONTESTPROP_BANDS:
        for region in REGIONS:
            score, trend = _cell(square, band, region, now)
            if score < 8:
                continue
            wspr, rbn = int(score * 0.6), int(score * 0.5) if band != 160 else 0
            rows.append({
                "band": band, "region": region, "score": round(score, 1), "trend_label": trend,
                "confidence": "high" if score > 66 else "medium" if score > 40 else "low",
                "paths_30": wspr, "rbn_spots_30": rbn, "normal_score": None, "delta_vs_normal": None,
                "latest": (now - timedelta(minutes=2 + wspr % 7)).isoformat(),
                "evidence_sources": ["WSPR", "RBN"] if rbn else ["WSPR"]})
    rows.sort(key=lambda r: -r["score"])

    def best(key, value):
        return next((r for r in rows if r[key] == value), None)
    bands = []
    for band in CONTESTPROP_BANDS:
        cells, b = [r for r in rows if r["band"] == band], best("band", band)
        bands.append({"band": band, "score": b["score"] if b else 0.0,
                      "trend_label": b["trend_label"] if b else "NO LIVE PATHS",
                      "best_region": b["region"] if b else None, "best_region_score": b["score"] if b else 0,
                      "paths_30": sum(r["paths_30"] for r in cells),
                      "rbn_spots_30": sum(r["rbn_spots_30"] for r in cells),
                      "confidence": b["confidence"] if b else "low", "delta_vs_normal": None,
                      "evidence_sources": ["WSPR", "RBN"] if b else []})
    regions = [{**(best("region", r) or {"band": None, "score": 0, "trend_label": "NO LIVE PATHS"}),
                "code": r} for r in REGIONS]
    stamp = now.isoformat()
    return {
        "generated_at": stamp, "source": "wspr.live", "locator": square, "bands": bands, "regions": regions,
        "openings": rows[:6],
        "space_weather": {"status": "QUIET", "generated_at": stamp, "kp_forecast_peak_24h": 3.0,
                          "solar_wind_speed": 412.0, "bz_gsm": -1.4, "r_scale": 0, "s_scale": 0, "g_scale": 0,
                          "xray_class": "C1.2", "xray_event_max_class": "C4.0", "partial_errors": []},
        "solar": {"ts": stamp, "f107": SFI, "kp": KP, "source": "Demonstration"},
        "feeds": {"wspr": {"health": "LIVE", "latest": stamp}, "rbn": {"health": "LIVE", "latest": stamp}},
    }


async def _status(square: str) -> dict:
    return {"overall": "good", "history_depth": {"days_present": 30, "target_days": 30, "percent": 100.0}}


async def _history(square: str) -> dict:
    hours = []
    for band in CONTESTPROP_BANDS:
        for h in range(24):
            wave = math.cos((h - 12) / 24 * 2 * math.pi)
            hours.append({"band": band, "hour": h, "samples": 120,
                          "avg_score": round(25 + (18 if band <= 20 else -18) * wave, 1)})
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "hours": hours}


async def _bands(square: str, bands: tuple[int, ...]) -> list[dict]:
    now = datetime.now(timezone.utc)
    out = []
    for band in bands:
        total = 0
        for region in REGIONS:
            score, trend = _cell(square, band, region, now)
            if score < 22:
                continue
            n = int(score / 1.6)
            total += n
            out.append({"band": band, "region": region, "p30": n, "tx": n // 3, "rx": n // 5, "p90": -20 + score / 5,
                        "p60": int(n * {"OPENING": 1.6, "CLOSING": 2.8}.get(trend, 2.0)),
                        "latest": int(now.timestamp()) - 240})
        out.append({"band": band, "region": None, "p30": total, "p60": total * 2, "tx": total // 4, "rx": total // 6,
                    "p90": -10.0, "latest": int(now.timestamp()) - 240})
    return out


async def _paths(square: str) -> list[dict]:
    now = datetime.now(timezone.utc)
    lat, lon = locator_to_latlon(square)
    out = []
    for band in CONTESTPROP_BANDS + DIRECT_BANDS:
        for region in REGIONS:
            score, _ = _cell(square, band, region, now)
            rng = random.Random(f"{region}{band}{now:%H}")
            rlat, rlon = REGION_CENTRES[region]
            to = (rlat + rng.uniform(-5, 5), rlon + rng.uniform(-7, 7))
            dist = path(lat, lon, *to)["distance_km"]
            if score > 45 and dist > 1500:
                out.append({"band": band, "region": region, "time": (now - timedelta(minutes=6)).isoformat(),
                            "tx": f"DEMO{rng.randint(1, 9)}", "tx_loc": "", "rx": f"DEMO{rng.randint(10, 19)}",
                            "rx_loc": "", "from": [lat, lon], "to": [round(to[0], 2), round(to[1], 2)],
                            "snr": int(-24 + score / 5), "distance_km": dist, "source": "Demonstration"})
    return out


async def _noaa() -> dict:
    now = datetime.now(timezone.utc)
    return {"wwv": {"issued": now.isoformat(), "sfi": SFI, "a_index": 7, "kp": KP},
            "dsd": {"date": (now - timedelta(days=1)).date().isoformat(), "ssn": 118, "sfi": int(SFI)}}


def demo_sources() -> dict:
    return {"live": _live, "status": _status, "history": _history, "bands": _bands, "paths": _paths, "noaa": _noaa}
