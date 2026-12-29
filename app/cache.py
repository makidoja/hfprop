"""Shared snapshots: one upstream fetch serves every connected browser."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import time
from typing import Any, Awaitable, Callable

log = logging.getLogger("hfprop")
BACKOFF_CAP = 900.0


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).astimezone(timezone.utc)


def age_seconds(value: Any, now: datetime | None = None) -> int | None:
    dt = value if isinstance(value, datetime) else parse_time(value)
    return None if dt is None else max(0, int(((now or utcnow()) - dt).total_seconds()))


class Source:
    """One upstream feed: last good data, freshness, and exponential backoff."""

    def __init__(self, name: str, label: str, fetch: Callable[[], Awaitable[Any]], *,
                 interval: float, stale_after: float, idle_interval: float | None = None,
                 retry_base: float = 30.0, on_data: Callable[[Any], None] | None = None) -> None:
        self.name, self.label, self._fetch = name, label, fetch
        self.interval, self.stale_after = interval, stale_after
        self.idle_interval = idle_interval or interval
        self.retry_base, self.on_data = retry_base, on_data
        self.data: Any = None
        self.fetched_at: datetime | None = None
        self.last_attempt: datetime | None = None
        self.last_error: str | None = None
        self.failures = 0
        self.version = 0
        self.busy = False
        self._done: float | None = None

    def restore(self, data: Any, fetched_at: datetime) -> None:
        """Load a persisted snapshot so that a restart does not repeat an expensive call."""
        self.data, self.fetched_at, self.version = data, fetched_at, self.version + 1
        self._done = time.monotonic() - max(0.0, (utcnow() - fetched_at).total_seconds())

    def delay(self, idle: bool) -> float:
        base = self.idle_interval if idle else self.interval
        if self.failures:
            return min(max(BACKOFF_CAP, base), self.retry_base * 2 ** min(self.failures - 1, 10))
        return base

    def due(self, idle: bool) -> bool:
        return not self.busy and (self._done is None
                                  or time.monotonic() - self._done >= self.delay(idle))

    async def refresh(self) -> bool:
        self.busy, self.last_attempt = True, utcnow()
        try:
            data = await self._fetch()
            if self.on_data:
                self.on_data(data)
            self.data, self.fetched_at = data, utcnow()
            self.version += 1
            if self.failures:
                log.info("%s recovered after %d failed attempts", self.name, self.failures)
            self.failures, self.last_error = 0, None
            return True
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # any upstream fault must leave the last good data in place
            self.failures += 1
            self.last_error = (f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__)[:200]
            # Log powers of two only, so a long outage cannot fill the journal.
            if self.failures & (self.failures - 1) == 0:
                log.warning("%s failed (%d in a row): %s", self.name, self.failures, self.last_error)
            return False
        finally:
            self._done, self.busy = time.monotonic(), False

    def state(self, now: datetime | None = None, idle: bool = False) -> str:
        if self.data is None:
            return "unavailable" if self.failures else "starting"
        limit = self.stale_after + (self.idle_interval if idle else 0)
        return "live" if (age_seconds(self.fetched_at, now) or 0) <= limit else "stale"

    def describe(self, now: datetime | None = None, idle: bool = False) -> dict:
        return {
            "name": self.name, "label": self.label, "state": self.state(now, idle),
            "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None,
            "age_seconds": age_seconds(self.fetched_at, now),
            "last_attempt": self.last_attempt.isoformat() if self.last_attempt else None,
            "consecutive_failures": self.failures, "last_error": self.last_error,
            "refresh_seconds": round(self.delay(idle)),
        }


class Scheduler:
    """Refreshes due sources, never more than `limit` upstream requests at once."""

    def __init__(self, sources: list[Source], *, limit: int = 2, idle_after: float = 600.0,
                 on_tick: Callable[[], None] | None = None) -> None:
        self.sources, self.idle_after, self.on_tick = sources, idle_after, on_tick
        self._sem = asyncio.Semaphore(limit)
        self._last_client = time.monotonic()
        self._wake = asyncio.Event()
        self._loop: asyncio.Task | None = None
        self._jobs: set[asyncio.Task] = set()

    @property
    def idle(self) -> bool:
        return time.monotonic() - self._last_client > self.idle_after

    def touch(self) -> None:
        was_idle = self.idle
        self._last_client = time.monotonic()
        if was_idle:
            self._wake.set()

    def add(self, sources: list[Source]) -> None:
        self.sources.extend(sources)
        self._wake.set()

    def remove(self, sources: list[Source]) -> None:
        gone = {id(s) for s in sources}
        self.sources[:] = [s for s in self.sources if id(s) not in gone]

    async def _run(self, source: Source) -> None:
        async with self._sem:
            await source.refresh()

    async def _main(self) -> None:
        while True:
            if self.on_tick:
                self.on_tick()
            for source in list(self.sources):
                if source.due(self.idle):
                    source.busy = True  # claimed while it queues behind the semaphore
                    job = asyncio.create_task(self._run(source))
                    self._jobs.add(job)
                    job.add_done_callback(self._jobs.discard)
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass

    def start(self) -> None:
        self._loop = asyncio.create_task(self._main())

    async def stop(self) -> None:
        tasks = [t for t in (self._loop, *self._jobs) if t]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
