"""Upstream clients.

ContestProp is read over loopback through its existing HTTP API only. HFProp never opens
ContestProp's database. The direct WSPR.live and NOAA queries cover data ContestProp does
not collect: the 60/30/17/12 m bands, individual station-to-station paths, the A index, the
sunspot number, and all WSPR evidence for visitors outside the home square.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
import re
from typing import Any

import httpx

from . import __version__
from .config import Settings
from .maidenhead import locator4_bounds
from .regions import REGION_NAMES, region_from_latlon, region_sql

WSPR_URL = "https://db1.wspr.live/"
NOAA_WWV = "https://services.swpc.noaa.gov/text/wwv.txt"
NOAA_DSD = "https://services.swpc.noaa.gov/text/daily-solar-indices.txt"

# WSPR.live labels a band by the integer MHz of its dial frequency.
WSPR_TO_METRES = {1: 160, 3: 80, 5: 60, 7: 40, 10: 30, 14: 20, 18: 17, 21: 15, 24: 12, 28: 10}
CONTESTPROP_BANDS = (160, 80, 40, 20, 15, 10)
DIRECT_BANDS = (60, 30, 17, 12)
ALL_BANDS = CONTESTPROP_BANDS + DIRECT_BANDS


def make_client(settings: Settings) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=8.0), follow_redirects=True,
        headers={"User-Agent": f"HFProp/{__version__} (+{settings.contact})"},
        limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
    )


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


class ContestProp:
    def __init__(self, client: httpx.AsyncClient, base: str) -> None:
        self.client, self.base = client, base

    async def _get(self, route: str, timeout: float, **params: Any) -> dict:
        r = await self.client.get(self.base + route, params=params, timeout=timeout)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict):
            raise ValueError(f"{route} did not return an object")
        return data

    async def live(self, square: str) -> dict:
        # The bare square is sent on purpose. ContestProp caches by the exact string, so
        # IO92 shares its own default page's snapshot where IO92VU would add a WSPR query.
        data = await self._get("/api/live", 45.0, locator=square)
        for key in ("bands", "regions", "openings", "feeds"):
            if key not in data:
                raise ValueError(f"/api/live is missing '{key}'")
        data.pop("greyline", None)  # recalculated here for the exact station position
        data["matrix"] = await self._matrix(square, data.get("generated_at"))
        return data

    async def _matrix(self, square: str, generated_at: str | None) -> list[dict]:
        """Every band/region row, from ContestProp 1.14.7 on. Optional: older versions answer 404."""
        try:
            data = await self._get("/api/live/matrix", 10.0, locator=square)
        except (httpx.HTTPError, ValueError):
            return []
        cells = data.get("cells")
        # Rows from a different refresh must not be shown under this snapshot's time.
        if data.get("generated_at") != generated_at or not isinstance(cells, list):
            return []
        return [c for c in cells if isinstance(c, dict)]

    async def data_status(self, square: str) -> dict:
        return await self._get("/api/data-status", 30.0, locator=square)

    async def history(self, square: str) -> dict:
        """Expensive upstream, so callers refresh it every few hours and persist it."""
        data = await self._get("/api/history", 90.0, locator=square, days=30)
        return {
            "generated_at": data.get("generated_at"),
            "hours": [{"band": h["band"], "hour": h["hour"], "avg_score": h["avg_score"],
                       "samples": h["samples"]} for h in data.get("hours", [])],
        }


def _endpoint_tests(square: str) -> tuple[str, str]:
    south, north, west, east = locator4_bounds(square)

    def inside(p: str) -> str:
        return (f"({p}_lat>={south:.4f} AND {p}_lat<{north:.4f} "
                f"AND {p}_lon>={west:.4f} AND {p}_lon<{east:.4f})")
    return inside("tx"), inside("rx")


def direct_bands_query(square: str, bands: tuple[int, ...]) -> str:
    """Band and region totals for the last hour, with a per-band total from ROLLUP."""
    tx, rx = _endpoint_tests(square)
    numbers = ",".join(str(w) for w, m in WSPR_TO_METRES.items() if m in bands)
    return (f"WITH {tx} AS l,if(l,rx_lat,tx_lat) AS lat,if(l,rx_lon,tx_lon) AS lon,"
            f"time>=now()-1800 AS r,{region_sql('lat', 'lon')} AS region "
            "SELECT band,region,countIf(r) AS p30,count() AS p60,uniqExactIf(tx_sign,r) AS tx,"
            "uniqExactIf(rx_sign,r) AS rx,if(p30>0,quantileIf(0.9)(snr,r),-99) AS p90,"
            "toUnixTimestamp(max(time)) AS latest FROM wspr.rx "
            f"WHERE time>=now()-3600 AND band IN ({numbers}) AND l != {rx} "
            "GROUP BY band,region WITH ROLLUP FORMAT JSONCompact")


def station_paths_query(square: str) -> str:
    """The strongest individual path per band and 20x10 degree field, 1500 km and beyond."""
    tx, rx = _endpoint_tests(square)
    return (f"WITH {tx} AS l SELECT toUnixTimestamp(time) AS t,band,tx_sign,tx_loc,rx_sign,rx_loc,"
            "if(l,tx_lat,rx_lat) AS hlat,if(l,tx_lon,rx_lon) AS hlon,"
            "if(l,rx_lat,tx_lat) AS lat,if(l,rx_lon,tx_lon) AS lon,snr,distance FROM wspr.rx "
            f"WHERE time>=now()-1800 AND band IN (1,3,5,7,10,14,18,21,24,28) AND l != {rx} "
            "AND distance>=1500 ORDER BY snr DESC "
            "LIMIT 1 BY band,substring(if(l,rx_loc,tx_loc),1,2) LIMIT 150 FORMAT JSONCompact")


def _table(payload: dict) -> list[dict]:
    names = [m["name"] for m in payload["meta"]]
    return [dict(zip(names, row)) for row in payload["data"]]


def _iso(ts: Any) -> str:
    return datetime.fromtimestamp(int(ts), timezone.utc).isoformat()


def parse_direct_bands(payload: dict) -> list[dict]:
    """Rows with region None are totals for the whole band."""
    out = []
    for r in _table(payload):
        band, region = WSPR_TO_METRES.get(int(r["band"])), r["region"]
        if band is None or (region and region not in REGION_NAMES):
            continue  # band 0 is ROLLUP's grand total; OTHER counts only in the band total
        out.append({"band": band, "region": region or None, "p30": int(r["p30"]), "p60": int(r["p60"]),
                    "tx": int(r["tx"]), "rx": int(r["rx"]), "p90": float(r["p90"]), "latest": int(r["latest"])})
    return out


def parse_station_paths(payload: dict) -> list[dict]:
    out = []
    for r in _table(payload):
        band = WSPR_TO_METRES.get(int(r["band"]))
        nums = [_num(r[k]) for k in ("hlat", "hlon", "lat", "lon")]
        if band is None or any(n is None for n in nums):
            continue
        out.append({
            "band": band, "region": region_from_latlon(nums[2], nums[3]), "time": _iso(r["t"]),
            "tx": r["tx_sign"], "tx_loc": r["tx_loc"], "rx": r["rx_sign"], "rx_loc": r["rx_loc"],
            "from": [round(nums[0], 2), round(nums[1], 2)], "to": [round(nums[2], 2), round(nums[3], 2)],
            "snr": int(r["snr"]), "distance_km": int(r["distance"]), "source": "WSPR",
        })
    return out


class WsprDirect:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def _query(self, sql: str) -> dict:
        r = await self.client.get(WSPR_URL, params={"query": sql}, timeout=35.0)
        r.raise_for_status()
        return r.json()

    async def bands(self, square: str, bands: tuple[int, ...]) -> list[dict]:
        return parse_direct_bands(await self._query(direct_bands_query(square, bands)))

    async def paths(self, square: str) -> list[dict]:
        return parse_station_paths(await self._query(station_paths_query(square)))


_MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def parse_wwv(text: str) -> dict:
    """Read NOAA's WWV bulletin: solar flux, planetary A index and the latest estimated K."""
    issued = re.search(r":Issued:\s*(\d{4})\s+(\w{3})\s+(\d{1,2})\s+(\d{2})(\d{2})\s*UTC", text)
    if not issued:
        raise ValueError("WWV bulletin has no issue time")
    y, mon, d, hh, mm = issued.groups()
    when = datetime(int(y), _MONTHS[mon.lower()], int(d), int(hh), int(mm), tzinfo=timezone.utc)
    flat = " ".join(text.split())

    def find(pattern: str) -> float | None:
        m = re.search(pattern, flat, re.I)
        return _num(m.group(1)) if m else None
    return {
        "issued": when.isoformat(),
        "sfi": find(r"Solar flux (\d+)"),
        "a_index": find(r"A-index (?:was )?(\d+)"),
        "kp": find(r"K-index at \d{4} UTC on \d+ \w+ was (\d+(?:\.\d+)?)"),
    }


def parse_dsd(text: str) -> dict:
    """Read the newest row of NOAA's daily solar data: 10.7 cm flux and sunspot number."""
    rows = re.findall(r"^\s*(\d{4})\s+(\d{2})\s+(\d{2})\s+(-?\d+)\s+(-?\d+)\s", text, re.M)
    if not rows:
        raise ValueError("daily solar data has no rows")
    y, m, d, flux, ssn = max(rows)
    return {"date": f"{y}-{m}-{d}", "ssn": int(ssn) if int(ssn) >= 0 else None,
            "sfi": int(flux) if int(flux) > 0 else None}


class Noaa:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def indices(self) -> dict:
        out: dict[str, Any] = {}
        errors = []
        for key, url, parse in (("wwv", NOAA_WWV, parse_wwv), ("dsd", NOAA_DSD, parse_dsd)):
            try:
                r = await self.client.get(url)
                r.raise_for_status()
                out[key] = parse(r.text)
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(f"{key}: {exc}")
        if not out:
            raise RuntimeError("; ".join(errors))
        return out
