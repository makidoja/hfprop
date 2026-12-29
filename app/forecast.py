"""Rolling outlook for the next 12 hours.

The score is an uncalibrated ranking, not a probability. It combines a sun-position model
(sun elevation at five points along the great circle), ContestProp's 30-day hourly
band history, the pattern HFProp has recorded itself, and the latest evidence, whose
influence fades with lead time.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math

from .bearings import path, point_along
from .maidenhead import locator_to_latlon
from .propagation import BANDS, NEAR_KM
from .regions import REGION_CENTRES, REGION_NAMES, REGIONS
from .solar import _elevation, clamp, sun_declination_eot, twilight_strength

HORIZON_H = 12
STEP_MIN = 20
OPEN_SCORE = 50.0
MIN_RISE = 8.0
ASSUMED_SFI, ASSUMED_KP = 110.0, 2.0
_STORM = {160: 3.0, 80: 4.0, 40: 4.5, 20: 5.0, 15: 5.5, 10: 6.0}
# 60/30/17/12 m sit between two modelled bands; the weight is the share of the lower one.
_BETWEEN = {60: (80, 40, 0.5), 30: (40, 20, 0.55), 17: (20, 15, 0.45), 12: (15, 10, 0.45)}


def _daylight(el: float) -> float:
    """How well lit the F layer is, for the bands that need sunlight."""
    return clamp((el + 6.0) / 26.0, 0.0, 1.0)


def _darkness(el: float) -> float:
    """Freedom from D-layer absorption, for the bands that need darkness.

    Absorption is already heavy with the sun 10 degrees up, which matters in a UK winter
    when it never climbs much higher.
    """
    return clamp((8.0 - el) / 12.0, 0.0, 1.0)


def path_score(band: int, sun: tuple[float, ...], distance: float, high_lat: float,
               sfi: float, kp: float) -> float:
    """Score one band from the sun's elevation along the path: origin, three midpoints, target."""
    if band in _BETWEEN:
        lo, hi, w = _BETWEEN[band]
        return (w * path_score(lo, sun, distance, high_lat, sfi, kp)
                + (1 - w) * path_score(hi, sun, distance, high_lat, sfi, kp))
    lit = [_daylight(e) for e in sun]
    dark = [_darkness(e) for e in sun]
    day = math.sqrt(lit[0] * lit[-1]) * (0.5 + 0.5 * sum(lit[1:-1]) / len(lit[1:-1]))
    # One sunlit hop in the middle spoils a low-band path even when both ends are dark.
    night = math.sqrt(dark[0] * dark[-1]) * (0.3 + 0.7 * min(dark[1:-1]))
    grey = max(twilight_strength(sun[0]), twilight_strength(sun[-1]))
    flux = clamp((sfi - 70.0) / 130.0, 0.0, 1.0)
    if band == 160:
        s = 3 + 72 * night + 8 * grey * night - max(0.0, distance - 5500) / 320
    elif band == 80:
        s = 8 + 70 * night + 9 * grey * night - max(0.0, distance - 8500) / 480
    elif band == 40:
        s = 22 + 56 * night + 9 * grey + 5 * (1 - flux) - max(0.0, distance - 14500) / 850
    elif band == 20:
        s = 29 + 42 * day + 9 * night + 10 * flux + 6 * grey
    elif band == 15:
        s = 12 + 80 * day * (0.45 + 0.55 * flux) + 5 * grey
    else:
        s = 5 + 88 * day * flux + 4 * grey
    if band <= 20 and 2500 <= distance <= 15000:
        s += min(7.0, (distance - 2500) / 1800)
    storm = max(0.0, kp - 3.0) * _STORM[band]
    return clamp(s - storm * (1.0 if high_lat >= 58 else 0.55 if high_lat >= 48 else 0.25))


def _hour_shape(history: dict | None) -> dict[tuple[int, int], tuple[float, int]]:
    """How each hour compares with that band's own daily average, as a score adjustment."""
    per: dict[int, dict[int, tuple[float, int]]] = {}
    for h in (history or {}).get("hours", []):
        per.setdefault(int(h["band"]), {})[int(h["hour"])] = (float(h["avg_score"]), int(h["samples"]))
    shape = {}
    for band, hours in per.items():
        total = sum(n for _, n in hours.values())
        if len(hours) < 12 or total < 100:
            continue
        mean = sum(a * n for a, n in hours.values()) / total
        for hour, (avg, n) in hours.items():
            ratio = math.log2((avg + 3.0) / (mean + 3.0))
            shape[(band, hour)] = (clamp(12.0 * ratio, -14.0, 14.0) * min(1.0, n / 30.0), n)
    return shape


def build_forecast(locator: str, now: datetime, *, rows: dict, history: dict | None,
                   learned: dict, sfi: float | None, kp: float | None,
                   kp_peak: float | None) -> dict:
    now = now.astimezone(timezone.utc)
    lat, lon = locator_to_latlon(locator)
    use_sfi = sfi if sfi is not None else ASSUMED_SFI
    use_kp = kp if kp is not None else ASSUMED_KP
    later_kp = max(use_kp, kp_peak or 0.0)
    shape = _hour_shape(history)
    # Whole ten-minute steps: the model is far too coarse to justify odd minutes.
    first = now.replace(minute=now.minute // 10 * 10, second=0, microsecond=0)
    times = [first + timedelta(minutes=STEP_MIN * i) for i in range(HORIZON_H * 60 // STEP_MIN + 1)]
    suns = [sun_declination_eot(t) for t in times]
    origin = [_elevation(t, lat, lon, *s) for t, s in zip(times, suns)]
    found = []
    for region in REGIONS:
        rlat, rlon = REGION_CENTRES[region]
        geo = path(lat, lon, rlat, rlon)
        if geo["distance_km"] < NEAR_KM:
            continue
        high = max(abs(lat), abs(rlat))
        target = [_elevation(t, rlat, rlon, *s) for t, s in zip(times, suns)]
        mids = [point_along(lat, lon, rlat, rlon, f) for f in (0.25, 0.5, 0.75)]
        track = [(origin[i], *(_elevation(t, *m, *suns[i]) for m in mids), target[i]) for i, t in enumerate(times)]
        for band in BANDS:
            live = rows.get((band, region))
            if live and (live["stale"] or not live["count"]):
                live = None
            if live and live["status"] in ("strong", "moderate"):
                continue  # already open: it belongs in the observed list
            scores, days = [], 0
            for i, t in enumerate(times):
                lead = i * STEP_MIN / 60
                s = path_score(band, track[i], geo["distance_km"], high, use_sfi,
                               use_kp if lead < 3 else later_kp)
                s += shape.get((band, t.hour), (0.0, 0))[0]
                past = learned.get((band, region, t.hour))
                if past and past[1] >= 3:
                    w = min(0.5, past[1] / 28)
                    s = (1 - w) * s + w * past[0]
                    days = max(days, past[1])
                scores.append(s)
            if live:
                residual = clamp(live["score"] - scores[0], -30.0, 30.0)
                scores = [clamp(s + residual * math.exp(-i * STEP_MIN / 150)) for i, s in enumerate(scores)]
            if scores[0] >= OPEN_SCORE:
                continue  # the model already has it open, so there is no opening to predict
            start = next((i for i in range(1, len(scores) - 1)
                          if scores[i] >= OPEN_SCORE and scores[i + 1] >= OPEN_SCORE), None)
            if start is None:
                continue
            end = next((i for i in range(start, len(scores)) if scores[i] < OPEN_SCORE), None)
            peak = max(range(start, end or len(scores)), key=lambda i: scores[i])
            if scores[peak] - scores[0] < MIN_RISE:
                continue
            lead_min = start * STEP_MIN
            samples = shape.get((band, times[start].hour), (0, 0))[1]
            points, reasons = 0, []
            if band <= 20 and origin[start] > 0 and target[start] > 0:
                reasons.append("daylight at both ends")
            elif band >= 30 and origin[start] < -6 and target[start] < -6:
                reasons.append("darkness at both ends")
            if max(twilight_strength(origin[start]), twilight_strength(target[start])) > 0.6 and band >= 30:
                reasons.append("grey line")
            if samples >= 30:
                points += 1
                reasons.append("30-day history")
            if days >= 5:
                points += 1
                reasons.append(f"{days} days recorded here")
            if live:
                points += 1
                reasons.append("weak signals now")
                if live["trend"] == "opening":
                    points += 1
                    reasons.append("signals rising")
                elif live["trend"] == "closing":
                    points -= 1
                    reasons.append("signals falling")
            if lead_min <= 180:
                points += 1
            if sfi is None or kp is None:
                points -= 1
                reasons.append("solar data missing")
            if later_kp >= 5:
                points -= 1
                reasons.append(f"Kp {later_kp:g} forecast" if later_kp > use_kp else f"Kp {later_kp:g}")
            # "High" is reserved for forecasts resting on this station's own recorded pattern.
            confidence = "high" if points >= 4 and days >= 10 else "medium" if points >= 2 else "low"
            found.append({
                "band": band, "region": region, "name": REGION_NAMES[region], **geo,
                "start": times[start].isoformat(), "lead_minutes": lead_min,
                "end": times[end].isoformat() if end else None,
                "duration_minutes": (end - start) * STEP_MIN if end else None,
                "peak": times[peak].isoformat(), "model_score": round(scores[peak]),
                "confidence": confidence, "reasons": reasons, "predicted": True,
            })
    windows = {}
    for hours in (1, 3, 6, 12):
        near = [f for f in found if f["lead_minutes"] <= hours * 60]
        near.sort(key=lambda f: (-f["model_score"] - {"high": 12, "medium": 6, "low": 0}[f["confidence"]]
                                 - (5 if f["distance_km"] >= 3000 else -10)))
        picked, per_band, per_region = [], {}, {}
        for f in near:
            if per_band.get(f["band"], 0) >= 3 or per_region.get(f["region"], 0) >= 2:
                continue
            per_band[f["band"]] = per_band.get(f["band"], 0) + 1
            per_region[f["region"]] = per_region.get(f["region"], 0) + 1
            picked.append(f)
        windows[str(hours)] = sorted(picked[:12], key=lambda f: (f["lead_minutes"], -f["model_score"]))
    return {
        "generated_at": now.isoformat(), "locator": locator, "horizon_hours": HORIZON_H, "windows": windows,
        "inputs": {
            "solar_flux": sfi, "kp": kp, "kp_forecast_peak_24h": kp_peak,
            "assumed": [n for n, v in (("solar flux", sfi), ("Kp", kp)) if v is None],
            "history_hours": len(shape), "history_generated_at": (history or {}).get("generated_at"),
            "recorded_cells": len(learned), "live_cells": sum(1 for r in rows.values() if r["count"] and not r["stale"]),
        },
        "note": "Predicted, not observed. Scores rank likely openings; they are uncalibrated and are not probabilities.",
    }
