"""HFProp's own SQLite file: a bounded hourly pattern table and a few saved snapshots."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS pattern (
    square TEXT NOT NULL, band INTEGER NOT NULL, region TEXT NOT NULL, hour INTEGER NOT NULL,
    score REAL NOT NULL, days INTEGER NOT NULL, last_day TEXT NOT NULL,
    PRIMARY KEY (square, band, region, hour)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS saved (name TEXT PRIMARY KEY, stored_at TEXT NOT NULL, body TEXT NOT NULL);
"""
# At most 2 squares x 10 bands x 27 regions x 24 hours = 12,960 rows, so it cannot keep growing.
SMOOTHING = 0.2


class Store:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(folder / "hfprop.sqlite3")
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA synchronous=NORMAL")
        self.con.executescript(SCHEMA)
        self._hour: dict[str, str] = {}
        self._acc: dict[str, dict[tuple[int, str], list[float]]] = defaultdict(lambda: defaultdict(list))

    def close(self) -> None:
        self.con.close()

    def save(self, name: str, body: Any, when: datetime) -> None:
        with self.con:
            self.con.execute("INSERT OR REPLACE INTO saved VALUES(?,?,?)",
                             (name, when.isoformat(), json.dumps(body, separators=(",", ":"))))

    def load(self, name: str) -> tuple[Any, datetime] | None:
        row = self.con.execute("SELECT body,stored_at FROM saved WHERE name=?", (name,)).fetchone()
        return (json.loads(row[0]), datetime.fromisoformat(row[1])) if row else None

    def observe(self, square: str, rows: dict, now: datetime) -> bool:
        """Collect scores through the hour, then fold their mean into the pattern once."""
        hour = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H")
        flushed = False
        if self._hour.get(square, hour) != hour:
            self._flush(square, self._hour[square])
            flushed = True
        self._hour[square] = hour
        for key, row in rows.items():
            if row["count"] > 0 and not row["stale"] and not row.get("count_unknown"):
                self._acc[square][key].append(row["score"])
        return flushed

    def _flush(self, square: str, hour: str) -> None:
        day, hod = hour[:10], int(hour[11:13])
        with self.con:
            for (band, region), scores in self._acc.pop(square, {}).items():
                self.con.execute(
                    """INSERT INTO pattern VALUES(?,?,?,?,?,1,?)
                       ON CONFLICT(square,band,region,hour) DO UPDATE SET
                       score=score+?*(excluded.score-score), days=days+1, last_day=excluded.last_day
                       WHERE last_day<>excluded.last_day""",
                    (square, band, region, hod, sum(scores) / len(scores), day, SMOOTHING))

    def pattern(self, square: str) -> dict[tuple[int, str, int], tuple[float, int]]:
        return {(b, r, h): (s, d) for b, r, h, s, d in self.con.execute(
            "SELECT band,region,hour,score,days FROM pattern WHERE square=?", (square,))}
