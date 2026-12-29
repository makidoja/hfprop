"""Run HFProp against recorded upstream responses, shifted to the present.

    python -m tests.replay --port 8790
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import tempfile

from app import main as hfprop
from app.config import Settings
from app.shared_data import parse_dsd, parse_station_paths, parse_wwv

FIXTURES = Path(__file__).parent / "fixtures"
RECORDED = datetime(2026, 12, 29, 6, 22, 4, tzinfo=timezone.utc)
STAMP = re.compile(r"2026-12-29[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:\+00:00)?")


def recorded_live(now: datetime) -> dict:
    """The production /api/live response with every timestamp moved by the same amount."""
    shift = now - RECORDED

    def move(m: re.Match) -> str:
        text = m.group(0)
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (dt + shift).isoformat(sep=" " if " " in text else "T", timespec="seconds")
    return json.loads(STAMP.sub(move, (FIXTURES / "contestprop_live.json").read_text()))


def recorded_paths(now: datetime) -> list[dict]:
    raw = json.loads((FIXTURES / "wspr_paths.json").read_text())
    shift = int((now - RECORDED).total_seconds())
    raw["data"] = [[row[0] + shift, *row[1:]] for row in raw["data"]]
    return parse_station_paths(raw)


def sources() -> dict:
    async def live(square): return recorded_live(datetime.now(timezone.utc))
    async def status(square): return {"history_depth": {"days_present": 30, "target_days": 30}}
    async def history(square): return {"generated_at": None, "hours": []}
    async def paths(square): return recorded_paths(datetime.now(timezone.utc))

    async def bands(square):
        # The recorded individual paths on these bands; the live query returns nearer ones as well.
        out = []
        for p in recorded_paths(datetime.now(timezone.utc)):
            if p["band"] in (60, 30, 17, 12):
                out.append({"t": int(datetime.fromisoformat(p["time"]).timestamp()), "band": p["band"],
                            "region": p["region"], "tx": p["tx"], "rx": p["rx"], "snr": p["snr"]})
        return out

    async def noaa():
        return {"wwv": parse_wwv((FIXTURES / "wwv.txt").read_text()), "dsd": parse_dsd((FIXTURES / "dsd.txt").read_text())}
    return {"live": live, "status": status, "history": history, "bands": bands, "paths": paths, "noaa": noaa}


if __name__ == "__main__":
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    hfprop.demo_sources = sources
    uvicorn.run(hfprop.create_app(Settings(demo=True, data_dir=Path(tempfile.mkdtemp()))), port=ap.parse_args().port)
