"""Sun position, sunrise/sunset and grey-line windows.

Sun position follows NOAA's solar calculator equations, including the equation of time,
so sunrise and sunset are good to about a minute away from the poles. The grey-line
scoring is ContestProp's, applied to these positions.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math

from .bearings import path
from .regions import REGION_CENTRES, REGION_NAMES, REGIONS

UTC = timezone.utc
SUNRISE_ELEVATION = -0.833
LOW_BANDS = (160, 80, 40)
MIN_GREYLINE_KM = 2500.0


def clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def sun_declination_eot(dt: datetime) -> tuple[float, float]:
    """Return solar declination (degrees) and the equation of time (minutes)."""
    dt = dt.astimezone(UTC)
    jd = dt.timestamp() / 86400.0 + 2440587.5
    t = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360.0
    m = math.radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    c = (math.sin(m) * (1.914602 - t * (0.004817 + 0.000014 * t))
         + math.sin(2 * m) * (0.019993 - 0.000101 * t) + math.sin(3 * m) * 0.000289)
    omega = math.radians(125.04 - 1934.136 * t)
    lam = math.radians(l0 + c - 0.00569 - 0.00478 * math.sin(omega))
    eps0 = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - 0.001813 * t))) / 60) / 60
    eps = math.radians(eps0 + 0.00256 * math.cos(omega))
    decl = math.degrees(math.asin(math.sin(eps) * math.sin(lam)))
    y = math.tan(eps / 2) ** 2
    l0r = math.radians(l0)
    eot = 4 * math.degrees(
        y * math.sin(2 * l0r) - 2 * e * math.sin(m) + 4 * e * y * math.sin(m) * math.cos(2 * l0r)
        - 0.5 * y * y * math.sin(4 * l0r) - 1.25 * e * e * math.sin(2 * m))
    return decl, eot


def elevation(dt: datetime, lat: float, lon: float) -> float:
    decl, eot = sun_declination_eot(dt)
    return _elevation(dt, lat, lon, decl, eot)


def _elevation(dt: datetime, lat: float, lon: float, decl: float, eot: float) -> float:
    dt = dt.astimezone(UTC)
    minutes = dt.hour * 60 + dt.minute + dt.second / 60 + eot + 4 * lon
    ha = math.radians(minutes / 4 - 180)
    p, d = math.radians(lat), math.radians(decl)
    s = math.sin(p) * math.sin(d) + math.cos(p) * math.cos(d) * math.cos(ha)
    return math.degrees(math.asin(max(-1.0, min(1.0, s))))


def _crossing(lo: datetime, hi: datetime, lat: float, lon: float, level: float) -> datetime:
    rising = elevation(hi, lat, lon) > level
    for _ in range(20):
        mid = lo + (hi - lo) / 2
        if (elevation(mid, lat, lon) > level) == rising:
            hi = mid
        else:
            lo = mid
    return hi


def sun_events(now: datetime, lat: float, lon: float) -> dict:
    """Next sunrise and sunset, today's pair, and whether the sun is currently up."""
    now = now.astimezone(UTC)
    # Search around local solar time so that the station's own day is used worldwide.
    offset = timedelta(minutes=4 * lon)
    local_midnight = (now + offset).replace(hour=0, minute=0, second=0, microsecond=0) - offset
    events: list[tuple[datetime, str]] = []
    step = timedelta(minutes=20)
    prev_t = local_midnight
    prev = elevation(prev_t, lat, lon)
    for i in range(1, 2 * 72 + 1):
        t = local_midnight + i * step
        cur = elevation(t, lat, lon)
        if (prev > SUNRISE_ELEVATION) != (cur > SUNRISE_ELEVATION):
            kind = "sunrise" if cur > prev else "sunset"
            events.append((_crossing(prev_t, t, lat, lon, SUNRISE_ELEVATION), kind))
        prev_t, prev = t, cur
    day_end = local_midnight + timedelta(days=1)

    def first(kind: str, after: datetime, before: datetime | None = None) -> str | None:
        for t, k in events:
            if k == kind and t >= after and (before is None or t < before):
                return t.isoformat()
        return None

    el = elevation(now, lat, lon)
    return {
        "elevation": round(el, 1),
        "is_day": el > SUNRISE_ELEVATION,
        "sunrise": first("sunrise", local_midnight, day_end),
        "sunset": first("sunset", local_midnight, day_end),
        "next_sunrise": first("sunrise", now),
        "next_sunset": first("sunset", now),
        "station_on_greyline": -8.0 <= el <= 2.0,
    }


def twilight_strength(el: float) -> float:
    return math.exp(-0.5 * ((el + 4.0) / 5.0) ** 2)


def night_strength(el: float) -> float:
    return clamp((4.0 - el) / 16.0, 0.0, 1.0)


def greyline_score(origin_el: float, target_el: float, high_lat: float, kp: float) -> float:
    otw, ttw = twilight_strength(origin_el), twilight_strength(target_el)
    one_end = max(otw * night_strength(target_el), ttw * night_strength(origin_el))
    score = 100.0 * min(1.0, 0.55 * otw * ttw + 0.65 * one_end)
    storm = max(0.0, kp - 3.0)
    if high_lat >= 58:
        score -= storm * 7.0
    elif high_lat >= 48:
        score -= storm * 4.0
    return clamp(score)


def _bands_for(origin_el: float, target_el: float, distance: float) -> list[int]:
    """Low bands worth trying: darkness favours 160/80, distance favours 40."""
    dark = min(night_strength(origin_el), night_strength(target_el))
    dual = twilight_strength(origin_el) * twilight_strength(target_el)
    ranked = sorted((
        (5 + 98 * dark + 18 * dual - max(0.0, distance - 5500) / 320, 160),
        (14 + 86 * dark + 15 * dual - max(0.0, distance - 8500) / 480, 80),
        (34 + 58 * dark + 12 * dual - max(0.0, distance - 14500) / 850, 40),
    ), reverse=True)
    return [band for score, band in ranked if score >= ranked[0][0] - 12.0][:2]


def greyline_windows(lat: float, lon: float, now: datetime, kp: float,
                     hours: int = 12, step_min: int = 10) -> list[dict]:
    now = now.astimezone(UTC)
    start = now.replace(minute=now.minute // step_min * step_min, second=0, microsecond=0)
    # Look back far enough that a window already in progress keeps its true start.
    start -= timedelta(hours=4)
    step = timedelta(minutes=step_min)
    steps = int((hours + 4) * 60 / step_min)
    suns = [(start + i * step, *sun_declination_eot(start + i * step)) for i in range(steps + 1)]
    origin = [_elevation(t, lat, lon, d, e) for t, d, e in suns]
    windows = []
    for region in REGIONS:
        rlat, rlon = REGION_CENTRES[region]
        geo = path(lat, lon, rlat, rlon)
        if geo["distance_km"] < MIN_GREYLINE_KM:
            continue
        bonus = min(8.0, (geo["distance_km"] - MIN_GREYLINE_KM) / 1800.0)
        group: list[tuple] = []
        for i, (t, d, e) in enumerate(suns):
            tel = _elevation(t, rlat, rlon, d, e)
            score = greyline_score(origin[i], tel, max(abs(lat), abs(rlat)), kp)
            ok = score >= 28.0
            if ok:
                group.append((clamp(score + bonus), t, origin[i], tel))
            if group and (not ok or i == len(suns) - 1):
                peak = max(group)
                end = group[-1][1] + step
                if end > now:
                    station = twilight_strength(peak[2]) >= twilight_strength(peak[3])
                    flat, flon = (lat, lon) if station else (rlat, rlon)
                    rising = (elevation(peak[1] + step, flat, flon)
                              > elevation(peak[1] - step, flat, flon))
                    windows.append({
                        "region": region, "name": REGION_NAMES[region],
                        "start": group[0][1].isoformat(), "end": end.isoformat(),
                        "peak": peak[1].isoformat(),
                        # The search stops at the horizon, so this end time is a minimum.
                        "end_is_open": ok and i == len(suns) - 1,
                        "score": round(peak[0]), "active": group[0][1] <= now,
                        "bands": _bands_for(peak[2], peak[3], geo["distance_km"]),
                        "focus": "station" if station else "target",
                        "phase": "sunrise" if rising else "sunset",
                        **geo,
                    })
                group = []
    return windows


def build_greyline(lat: float, lon: float, now: datetime, kp: float, evidence: dict) -> dict:
    """Combine grey-line geometry with live evidence keyed by (band, region)."""
    active, upcoming = [], []
    for w in greyline_windows(lat, lon, now, kp):
        rows = [evidence[(b, w["region"])] for b in w["bands"] if (b, w["region"]) in evidence]
        rows = [r for r in rows if r["count"] > 0]
        live = max(rows, key=lambda r: r["score"], default=None)
        w["evidence"] = None if live is None else {
            "band": live["band"], "status": live["status"], "score": live["score"],
            "sources": live["sources"], "count": live["count"], "confidence": live["confidence"],
        }
        w["priority"] = w["score"] + (0.4 * live["score"] if live else 0.0)
        (active if w["active"] else upcoming).append(w)
    active.sort(key=lambda w: -w["priority"])
    upcoming.sort(key=lambda w: (w["start"], -w["priority"]))
    return {
        "station": sun_events(now, lat, lon), "active": active[:6], "upcoming": upcoming[:8],
        "note": "Grey-line windows are calculated from sun position. Only entries with "
                "evidence listed have been heard.",
    }
