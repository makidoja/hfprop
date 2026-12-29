"""Turn upstream evidence into the display model.

Two rules run through this file. Nothing is scored without observations behind it, and a
lack of spots is reported as "no evidence", never as a closed band.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import math
from typing import Any

from .bearings import path
from .cache import age_seconds, parse_time
from .maidenhead import locator_to_latlon
from .regions import REGION_CENTRES, REGION_GROUPS, REGION_NAMES, REGION_NOTES, REGIONS
from .shared_data import CONTESTPROP_BANDS, DIRECT_BANDS

BANDS = (160, 80, 60, 40, 30, 20, 17, 15, 12, 10)
DX_KM = 3000
STALE_SECONDS = 300          # older than this and the evidence is marked stale
EXPIRE_SECONDS = 3 * 3600    # older than this and it no longer describes now
GROUP_OF = {r: g for g, members in REGION_GROUPS for r in members}
_CONFIDENCE = {"low": 0, "medium": 1, "high": 2}


# --- scoring for the directly collected bands: same formulas as ContestProp ---------------

def evidence_score(paths_per_hour: float, p90_snr: float) -> float:
    strength = 1.0 / (1.0 + math.exp(-((p90_snr + 7.0) / 3.5)))
    density = 1.0 - math.exp(-paths_per_hour / 20.0)
    return round(100.0 * strength * (0.35 + 0.65 * density), 1)


def trend_of(recent: int, hour: int) -> str:
    previous = max(0, hour - recent)
    if recent < 3 and previous < 3:
        return "stable"
    ratio = (recent + 2.0) / (previous + 2.0)
    return "opening" if ratio >= 1.2 else "closing" if ratio <= 0.83 else "stable"


def confidence_of(paths: int, tx: int, rx: int) -> str:
    if paths >= 30 and tx >= 10 and rx >= 6:
        return "high"
    if paths >= 9 and tx >= 4 and rx >= 3:
        return "medium"
    return "low"


def _trend_word(label: Any) -> str:
    text = str(label or "").upper()
    return "opening" if "OPENING" in text else "closing" if "CLOSING" in text else "stable"


def status_of(score: float, count: int, trend: str, confidence: str) -> str:
    """none / poor / marginal / moderate / strong, using ContestProp's score thresholds."""
    if count <= 0:
        return "none"
    if score >= 58:
        # One loud station is not a strong opening. ContestProp's low-confidence rows can
        # rest on a single remote call sign, so they stop at "moderate".
        return "moderate" if confidence == "low" else "strong"
    if score >= 40:
        return "moderate"
    if score >= 22 or trend == "opening":
        return "marginal"
    return "poor"


def _row(band: int, region: str, score: float, trend: str, confidence: str, *, wspr: int,
         rbn: int, latest: Any, normal: float | None, delta: float | None,
         sources: list[str]) -> dict:
    count = wspr + rbn
    latest_dt = parse_time(latest)
    return {
        "band": band, "region": region, "name": REGION_NAMES[region],
        "score": round(score, 1), "status": status_of(score, count, trend, confidence),
        "trend": trend, "confidence": confidence, "wspr": wspr, "rbn": rbn, "count": count,
        "latest": latest_dt.isoformat() if latest_dt else None,
        "normal_score": normal, "delta": delta,
        "sources": [s for s, n in (("WSPR", wspr), ("RBN", rbn)) if n > 0] or list(sources),
    }


def rows_from_contestprop(live: dict) -> dict[tuple[int, str], dict]:
    """Collect every (band, region) cell ContestProp exposes.

    From 1.14.7 the matrix endpoint supplies all of them. Before that, /api/live gives six
    openings plus the single best band for each region, so missing cells are unknown, not closed.
    """
    rows: dict[tuple[int, str], dict] = {}
    cells = [(c.get("region"), c) for c in live.get("matrix") or []]
    cells += [(o.get("region"), o) for o in live.get("openings") or []]
    cells += [(r.get("code"), r) for r in live.get("regions") or []]
    for region, r in cells:
        band = r.get("band")
        if region not in REGION_NAMES or band not in CONTESTPROP_BANDS or (band, region) in rows:
            continue
        rows[(band, region)] = _row(
            band, region, float(r.get("score") or 0), _trend_word(r.get("trend_label")),
            str(r.get("confidence") or "low").lower(), wspr=int(r.get("paths_30") or 0),
            rbn=int(r.get("rbn_spots_30") or 0), latest=r.get("latest"),
            normal=r.get("normal_score"), delta=r.get("delta_vs_normal"),
            sources=r.get("evidence_sources") or [])
    # A band's own best region can be missing from both lists above.
    for b in live.get("bands") or []:
        key = (b.get("band"), b.get("best_region"))
        if key[0] in CONTESTPROP_BANDS and key[1] in REGION_NAMES and key not in rows:
            total = int(b.get("paths_30") or 0) + int(b.get("rbn_spots_30") or 0)
            if total:
                row = _row(key[0], key[1], float(b.get("best_region_score") or 0),
                           _trend_word(b.get("trend_label")), "low", wspr=0, rbn=0, latest=None,
                           normal=None, delta=None, sources=b.get("evidence_sources") or [])
                # The API gives a score here but not this cell's own spot count.
                row.update(count=1, count_unknown=True)
                row["status"] = status_of(row["score"], 1, row["trend"], "low")
                rows[key] = row
    return rows


def rows_from_direct(spots: list[dict], now: datetime) -> tuple[dict, list[dict]]:
    """Score the 60/30/17/12 m bands from individual WSPR spots."""
    ts = now.timestamp()
    cells: dict[tuple[int, str], list[dict]] = defaultdict(list)
    for s in spots:
        if 0 <= ts - s["t"] + 120 <= 3720:
            cells[(s["band"], s["region"])].append(s)
    rows = {}
    for (band, region), items in cells.items():
        recent = [s for s in items if ts - s["t"] <= 1800]
        score, conf = 0.0, "low"
        if recent:
            snrs = sorted(s["snr"] for s in recent)
            p90 = snrs[min(len(snrs) - 1, math.ceil(len(snrs) * 0.9) - 1)]
            score = evidence_score(len(recent) * 2, p90)
            conf = confidence_of(len(recent), len({s["tx"] for s in recent}),
                                 len({s["rx"] for s in recent}))
        rows[(band, region)] = _row(
            band, region, score, trend_of(len(recent), len(items)), conf, wspr=len(recent), rbn=0,
            latest=datetime.fromtimestamp(max(s["t"] for s in items), timezone.utc),
            normal=None, delta=None, sources=["WSPR"])
    summaries = []
    for band in DIRECT_BANDS:
        cur = sorted((r for (b, _), r in rows.items() if b == band and r["count"]),
                     key=lambda r: -r["score"])
        top = cur[:3]
        score = 0.6 * top[0]["score"] + 0.4 * sum(r["score"] for r in top) / len(top) if top else 0.0
        spots30 = [s for s in spots if s["band"] == band and 0 <= ts - s["t"] + 120 <= 1920]
        hour = sum(len(v) for (b, _), v in cells.items() if b == band)
        summaries.append({
            "band": band, "score": round(score, 1), "wspr": len(spots30), "rbn": 0,
            "trend": trend_of(len(spots30), hour),
            "confidence": confidence_of(len(spots30), len({s["tx"] for s in spots30}),
                                        len({s["rx"] for s in spots30})),
            "delta": None, "sources": ["WSPR"] if spots30 else [],
        })
    return rows, summaries


# --- space weather ------------------------------------------------------------------------

def _measure(key: str, label: str, value: Any, unit: str, source: str, observed: Any,
             now: datetime, stale_after: int, note: str = "") -> dict:
    dt = parse_time(observed)
    age = age_seconds(dt, now)
    ok = value is not None and value != ""
    return {"key": key, "label": label, "value": value if ok else None, "unit": unit,
            "source": source if ok else None, "time": dt.isoformat() if ok and dt else None,
            "age_seconds": age if ok else None, "note": note,
            "state": "unavailable" if not ok else
                     "stale" if age is None or age > stale_after else "live"}


def _flux_class(value: Any) -> str:
    return str(value or "")[:1].upper()


def build_solar(live: dict | None, noaa: dict | None, now: datetime) -> dict:
    sw = dict((live or {}).get("space_weather") or {})
    if sw.get("status") == "UNAVAILABLE":
        sw = {}
    solar = dict((live or {}).get("solar") or {})
    # With an empty database ContestProp returns placeholder values (F10.7 120, Kp 2).
    # Those are model defaults, not measurements.
    if solar.get("source") == "bootstrap":
        solar = {}
    wwv, dsd = (noaa or {}).get("wwv") or {}, (noaa or {}).get("dsd") or {}
    collected = sw.get("generated_at")
    errors = " ".join(str(e) for e in sw.get("partial_errors") or [])
    shared, bulletin = "NOAA SWPC via ContestProp", "NOAA SWPC WWV bulletin"

    kp, kp_time, kp_src = solar.get("kp"), solar.get("ts"), shared
    kp_age = age_seconds(kp_time, now)
    if wwv.get("kp") is not None and (kp is None or kp_age is None or kp_age > 6 * 3600):
        kp, kp_time, kp_src = wwv["kp"], wwv["issued"], bulletin
    sfi, sfi_time, sfi_src = solar.get("f107"), solar.get("ts"), shared
    if sfi is None and wwv.get("sfi") is not None:
        sfi, sfi_time, sfi_src = wwv["sfi"], wwv["issued"], bulletin

    hour, day = 3600, 86400
    # ContestProp reports scale 0 both for "none" and when NOAA's scales feed failed.
    scales_ok = bool(sw) and "noaa-scales" not in errors
    r_scale = int(sw.get("r_scale") or 0) if scales_ok else None
    g_scale = max(int(sw.get("g_scale") or 0), min(5, max(0, math.floor(kp) - 4)) if kp else 0)
    storm = None if kp is None else ("None" if g_scale == 0 else f"G{g_scale}")
    items = [
        _measure("sfi", "Solar flux", sfi, "sfu", sfi_src, sfi_time, now, 36 * hour),
        _measure("ssn", "Sunspot number", dsd.get("ssn"), "", "NOAA SWPC daily indices",
                 f"{dsd['date']}T23:59:00+00:00" if dsd.get("date") else None, now, 2 * day + 6 * hour),
        _measure("kp", "Kp index", kp, "", kp_src, kp_time, now, 9 * hour, "Latest observed 3-hour value"),
        _measure("a", "A index", wwv.get("a_index"), "", bulletin, wwv.get("issued"), now, 12 * hour,
                 "Estimated planetary A for the previous UTC day"),
        _measure("wind", "Solar wind", sw.get("solar_wind_speed"), "km/s", shared, collected, now, hour),
        _measure("bz", "IMF Bz", sw.get("bz_gsm"), "nT", shared, collected, now, hour),
        _measure("storm", "Geomagnetic storm", storm, "", kp_src, kp_time, now, 9 * hour),
        _measure("flare", "X-ray level", sw.get("xray_class"), "", shared, collected, now, hour,
                 f"Latest flare peaked at {sw['xray_event_max_class']}" if sw.get("xray_event_max_class") else ""),
        _measure("blackout", "Radio blackout",
                 None if r_scale is None else ("None" if r_scale == 0 else f"R{r_scale}"),
                 "", shared, collected, now, hour),
    ]
    by = {i["key"]: i for i in items}

    def fresh(key: str) -> Any:
        return by[key]["value"] if by[key]["state"] == "live" else None

    impacts = []

    def add(level: str, text: str) -> None:
        impacts.append({"level": level, "text": text})
    f_kp, f_bz, f_wind, f_sfi = fresh("kp"), fresh("bz"), fresh("wind"), fresh("sfi")
    if fresh("blackout") not in (None, "None"):
        add("bad" if r_scale >= 2 else "warn",
            f"Radio blackout {fresh('blackout')}. Paths crossing the daylight side fade, lowest bands first.")
    elif _flux_class(fresh("flare")) in {"M", "X"}:
        add("warn", f"X-ray level {fresh('flare')}. Expect extra absorption on daylight paths.")
    if f_kp is not None and f_kp >= 5:
        add("bad", f"Geomagnetic storm, Kp {f_kp:g}. Polar paths to Japan, Alaska and the Pacific suffer "
                   "most, and 15 to 10 m may close early.")
    elif f_kp is not None and f_kp >= 3.5:
        add("warn", f"Unsettled field, Kp {f_kp:g}. Polar paths may be weak or fluttery.")
    if f_bz is not None and f_wind is not None and f_bz <= -5 and f_wind >= 400:
        add("warn", f"Bz is {f_bz:g} nT southward with {f_wind:g} km/s wind. Kp may rise in the next few hours.")
    if sw.get("s_scale") and scales_ok and by["blackout"]["state"] == "live":
        add("bad", f"Solar radiation storm S{sw['s_scale']}. Polar-cap absorption is likely.")
    if f_sfi is not None and f_sfi < 90:
        add("info", f"Low solar flux ({f_sfi:g}). Expect short, unreliable openings on 12 and 10 m.")
    elif f_sfi is not None and f_sfi >= 150:
        add("good", f"High solar flux ({f_sfi:g}). It supports 15 to 10 m on daylight paths.")
    if not impacts and f_kp is not None:
        add("good", f"Quiet field, Kp {f_kp:g}. No geomagnetic problem for polar paths.")
    if f_kp is None:
        add("info", "No current Kp reading, so geomagnetic effects cannot be judged.")
    peak = sw.get("kp_forecast_peak_24h") if (age_seconds(collected, now) or 9e9) <= 6 * hour else None
    return {"items": items, "impacts": impacts[:4], "kp": kp if by["kp"]["state"] == "live" else None,
            "sfi": sfi if by["sfi"]["state"] == "live" else None, "kp_forecast_peak_24h": peak}


# --- display model ------------------------------------------------------------------------

def evidence_state(live: dict | None, now: datetime) -> dict:
    """Judge ContestProp's evidence by its own timestamps, not by when it was fetched."""
    if live is None:
        return {"state": "unavailable", "time": None, "age_seconds": None, "reason": "ContestProp has not answered yet"}
    generated = live.get("generated_at")
    age = age_seconds(generated, now)
    out = {"state": "live", "time": generated, "age_seconds": age, "reason": None}
    wspr = ((live.get("feeds") or {}).get("wspr") or {}).get("health")
    if age is None or age > EXPIRE_SECONDS:
        out.update(state="expired", reason="Last evidence is over 3 hours old")
    elif age > STALE_SECONDS:
        out.update(state="stale", reason="Live evidence has stopped updating")
    elif live.get("source") != "wspr.live" or wspr in {"STALE", "DEGRADED"}:
        latest = ((live.get("feeds") or {}).get("wspr") or {}).get("latest")
        out.update(state="stale", time=latest, age_seconds=age_seconds(latest, now),
                   reason="WSPR.live is not updating, so older WSPR evidence is shown")
    return out


def gather(live: dict | None, direct: list[dict] | None, direct_at: datetime | None,
           now: datetime) -> dict:
    """Merge both evidence sources. Expired evidence is dropped rather than displayed."""
    cp = evidence_state(live, now)
    rows: dict[tuple[int, str], dict] = {}
    bands: dict[int, dict] = {}
    if live and cp["state"] != "expired":
        rows.update(rows_from_contestprop(live))
        for b in live["bands"]:
            if b.get("band") in CONTESTPROP_BANDS:
                bands[b["band"]] = {
                    "band": b["band"], "score": float(b.get("score") or 0),
                    "wspr": int(b.get("paths_30") or 0), "rbn": int(b.get("rbn_spots_30") or 0),
                    "trend": _trend_word(b.get("trend_label")),
                    "confidence": str(b.get("confidence") or "low").lower(),
                    "delta": b.get("delta_vs_normal"), "sources": b.get("evidence_sources") or [],
                }
    dage = age_seconds(direct_at, now)
    dstate = ("unavailable" if direct is None else "expired" if dage > EXPIRE_SECONDS
              else "stale" if dage > 1200 else "live")
    if dstate in ("live", "stale"):
        # Score the spots as at collection time; staleness is flagged separately.
        drows, dbands = rows_from_direct(direct, direct_at)
        rows.update(drows)
        bands.update({b["band"]: b for b in dbands})
    for (band, _), r in rows.items():
        r["stale"] = (dstate if band in DIRECT_BANDS else cp["state"]) != "live"
    return {"rows": rows, "bands": bands, "contestprop": cp,
            "direct": {"state": dstate, "time": direct_at.isoformat() if direct_at else None,
                       "age_seconds": dage}}


def _outlook(bands: list[dict]) -> dict:
    known = [b for b in bands if b["status"] not in ("none", "unavailable") and not b["stale"]]
    open_now = [b["band"] for b in known if b["status"] in ("strong", "moderate")]
    if not known:
        return {"direction": "unknown", "open_bands": [], "rising": [], "falling": []}
    rising = [b["band"] for b in known if b["trend"] == "opening"]
    falling = [b["band"] for b in known if b["trend"] == "closing"]
    diff = len(rising) - len(falling)
    return {"direction": "improving" if diff >= 2 else "deteriorating" if diff <= -2 else "steady",
            "open_bands": open_now, "rising": rising, "falling": falling}


def build_live(locator: str, monitored: bool, evidence: dict, paths: list[dict],
               paths_at: datetime | None, solar: dict, greyline: dict, now: datetime) -> dict:
    lat, lon = locator_to_latlon(locator)
    geo = {r: path(lat, lon, *REGION_CENTRES[r]) for r in REGIONS}
    rows = [{**r, **geo[r["region"]]} for r in evidence["rows"].values()]
    now_ts = now.timestamp()
    fresh_paths = []
    for p in paths:
        t = parse_time(p["time"])
        if t and now_ts - t.timestamp() <= EXPIRE_SECONDS:
            g = path(lat, lon, *p["to"])
            fresh_paths.append({**p, "bearing": g["bearing"], "compass": g["compass"],
                                "stale": now_ts - t.timestamp() > 3600})

    def target(row: dict | None) -> dict | None:
        return None if row is None else {k: row[k] for k in (
            "region", "name", "bearing", "compass", "distance_km", "score", "status", "confidence", "trend")}

    bands = []
    for band in BANDS:
        s = evidence["bands"].get(band)
        cells = sorted((r for r in rows if r["band"] == band and r["count"] > 0), key=lambda r: -r["score"])
        dx = next((r for r in cells if r["distance_km"] >= DX_KM and r["score"] >= 10), None)
        heard = [p for p in fresh_paths if p["band"] == band and not p["stale"] and p["distance_km"] >= DX_KM]
        farthest = max(heard, key=lambda p: p["distance_km"], default=None)
        feed = evidence["direct"] if band in DIRECT_BANDS else evidence["contestprop"]
        if s is None:
            bands.append({"band": band, "status": "unavailable", "score": None, "trend": None,
                          "confidence": None, "wspr": 0, "rbn": 0, "sources": [], "delta": None,
                          "best": None, "dx": None, "heard": farthest, "stale": feed["state"] == "expired",
                          "note": "Not monitored" if not monitored else
                                  "Evidence expired" if feed["state"] == "expired" else
                                  "No data source" if feed["state"] == "off" else
                                  "Waiting for WSPR.live" if band in DIRECT_BANDS else "Waiting for ContestProp"})
            continue
        count = s["wspr"] + s["rbn"]
        bands.append({**s, "status": status_of(s["score"], count, s["trend"], s["confidence"]),
                      "best": target(cells[0] if cells else None), "dx": target(dx), "heard": farthest,
                      "stale": feed["state"] != "live",
                      "note": "" if count else "No spots in 30 minutes. The band may still be open."})
    regions = []
    for r in REGIONS:
        cells = sorted((x for x in rows if x["region"] == r), key=lambda x: -x["score"])
        clat, clon = REGION_CENTRES[r]
        regions.append({"code": r, "name": REGION_NAMES[r], "note": REGION_NOTES.get(r, ""),
                        "group": GROUP_OF[r], "lat": clat, "lon": clon, **geo[r], "bands": cells})
    openings = sorted((r for r in rows if r["count"] > 0 and r["score"] >= 22),
                      key=lambda r: (-r["score"], -r["count"]))
    return {
        "generated_at": now.isoformat(), "locator": locator, "lat": round(lat, 4), "lon": round(lon, 4),
        "square": locator[:4], "monitored": monitored,
        "evidence": {"contestprop": evidence["contestprop"], "direct": evidence["direct"],
                     "paths_time": paths_at.isoformat() if paths_at else None},
        "outlook": _outlook(bands), "bands": bands, "regions": regions, "openings": openings[:24],
        "paths": sorted(fresh_paths, key=lambda p: -p["distance_km"]), "solar": solar, "greyline": greyline,
        "notes": {
            "evidence": "WSPR and RBN show that a signal path exists. They do not show that SSB would "
                        "get through, and no spots does not mean a band is closed.",
            "bearings": "Region headings point at the centre of a large area. Headings are degrees true.",
            "long_path": "The long-path heading is calculated. It is not evidence of long-path propagation.",
        },
    }
