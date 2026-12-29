"""Great-circle geometry. All bearings are degrees true."""
from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0088
EARTH_CIRCUMFERENCE_KM = 2 * math.pi * EARTH_RADIUS_KM
_POINTS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(y, x)) % 360.0


def point_along(lat1: float, lon1: float, lat2: float, lon2: float, f: float) -> tuple[float, float]:
    """The point a fraction f of the way along the short great-circle path."""
    a1, o1, a2, o2 = map(math.radians, (lat1, lon1, lat2, lon2))
    w = distance_km(lat1, lon1, lat2, lon2) / EARTH_RADIUS_KM
    if w < 1e-9:
        return lat1, lon1
    k1, k2 = math.sin((1 - f) * w) / math.sin(w), math.sin(f * w) / math.sin(w)
    x = k1 * math.cos(a1) * math.cos(o1) + k2 * math.cos(a2) * math.cos(o2)
    y = k1 * math.cos(a1) * math.sin(o1) + k2 * math.cos(a2) * math.sin(o2)
    z = k1 * math.sin(a1) + k2 * math.sin(a2)
    return math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))


def compass_point(deg: float) -> str:
    return _POINTS[int((deg % 360 + 11.25) // 22.5) % 16]


def path(lat1: float, lon1: float, lat2: float, lon2: float) -> dict:
    """Short-path and long-path geometry. The long path is arithmetic, not evidence."""
    sp = bearing_deg(lat1, lon1, lat2, lon2)
    dist = distance_km(lat1, lon1, lat2, lon2)
    # Round once so that the two whole-degree headings are always exactly reciprocal.
    sp_i = int(sp + 0.5) % 360
    return {
        "bearing": sp_i,
        "compass": compass_point(sp),
        "distance_km": round(dist),
        "lp_bearing": (sp_i + 180) % 360,
        "lp_distance_km": round(EARTH_CIRCUMFERENCE_KM - dist),
    }
