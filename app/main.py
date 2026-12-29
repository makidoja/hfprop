"""HFProp web application."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime
import logging
from pathlib import Path
import time

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .cache import Scheduler, Source, age_seconds, utcnow
from .config import Settings, load_settings
from .demo import demo_sources
from .forecast import build_forecast
from .maidenhead import locator_to_latlon, normalise_locator4
from .propagation import build_live, build_solar, evidence_state, gather
from .shared_data import ALL_BANDS, DIRECT_BANDS, ContestProp, Noaa, WsprDirect, make_client
from .solar import build_greyline
from .store import Store

BASE = Path(__file__).resolve().parent
FORECAST_SECONDS = 900
VISITOR_SECONDS = 600       # a visitor square is dropped this long after its last viewer
NEW_SQUARES_PER_MINUTE = 5  # with 15 squares this stays under WSPR.live's 20 requests a minute
NOT_INTEGRATED = [
    {"label": "PSK Reporter", "note": "Not connected. Its API allows grid-square lookups, about one every 5 minutes."},
    {"label": "DX Cluster", "note": "Not connected. ContestProp has no cluster feed to share."},
    {"label": "NCDXF/IARU beacons", "note": "Not connected. There is no reception feed for this station."},
    {"label": "Ionosonde / MUF", "note": "Not connected. GIRO's data-use terms need checking first."},
]


class Memo:
    """Small bounded cache for payloads built from the shared snapshots."""

    def __init__(self, size: int = 96) -> None:
        self.size, self._items = size, OrderedDict()

    def get(self, key, seconds: float, make):
        hit = self._items.get(key)
        if hit and time.monotonic() - hit[0] < seconds:
            self._items.move_to_end(key)
            return hit[1]
        value = make()
        self._items[key] = (time.monotonic(), value)
        self._items.move_to_end(key)
        while len(self._items) > self.size:
            self._items.popitem(last=False)
        return value


class Station:
    """A home square: ContestProp's WSPR and RBN evidence plus the bands it does not collect."""

    coverage = "full"

    def __init__(self, hub: "Hub", square: str) -> None:
        s, api = hub.settings, hub.api
        self.square, self.hub = square, hub
        self.live = Source(f"contestprop-live:{square}", "ContestProp live (WSPR + RBN)",
                           lambda: api["live"](square), interval=s.live_interval, stale_after=300,
                           idle_interval=s.idle_interval, retry_base=20, on_data=self._observe)
        self.status = Source(f"contestprop-status:{square}", "ContestProp collectors",
                             lambda: api["status"](square), interval=s.status_interval,
                             stale_after=2 * s.status_interval, idle_interval=4 * s.status_interval)
        self.history = Source(f"contestprop-history:{square}", "30-day hourly history",
                              lambda: api["history"](square), interval=s.history_interval,
                              stale_after=2 * s.history_interval, retry_base=600, on_data=self._save_history)
        self.sources = [self.live, self.status, self.history]
        self.direct = self.paths = None
        if s.direct_wspr:
            self.direct = Source(f"wspr-bands:{square}", "WSPR.live 60/30/17/12 m", lambda: api["bands"](square, DIRECT_BANDS),
                                 interval=s.wspr_interval, stale_after=1200,
                                 idle_interval=max(s.wspr_interval, s.idle_interval), retry_base=60)
            self.paths = Source(f"wspr-paths:{square}", "WSPR.live station paths", lambda: api["paths"](square),
                                interval=s.wspr_interval, stale_after=1200,
                                idle_interval=2 * max(s.wspr_interval, s.idle_interval), retry_base=60)
            self.sources += [self.direct, self.paths]
        saved = None if s.demo else hub.store.load(f"history:{square}")
        if saved:
            self.history.restore(*saved)
        self.pattern = hub.store.pattern(square)

    def _save_history(self, data: dict) -> None:
        if not self.hub.settings.demo:
            self.hub.store.save(f"history:{self.square}", data, utcnow())

    def evidence(self, now: datetime, live: dict | None = None) -> dict:
        d = self.direct
        ev = gather(live or self.live.data, d.data if d else None, d.fetched_at if d else None, now)
        if d is None:
            ev["direct"]["state"] = "off"
        return ev

    def _observe(self, live: dict) -> None:
        if self.hub.settings.demo:
            return
        now = utcnow()
        if self.hub.store.observe(self.square, self.evidence(now, live)["rows"], now):
            self.pattern = self.hub.store.pattern(self.square)

    @property
    def version(self) -> tuple:
        return tuple(s.version for s in self.sources)


class Visitor:
    """Any other square: WSPR.live only, on all ten bands, while somebody is looking at it."""

    coverage = "wspr"
    history = live = status = None

    def __init__(self, hub: "Hub", square: str) -> None:
        s, api = hub.settings, hub.api
        self.square, self.pattern, self.seen = square, {}, time.monotonic()
        self.direct = Source(f"wspr-bands:{square}", "WSPR.live, all bands", lambda: api["bands"](square, ALL_BANDS),
                             interval=s.wspr_interval, stale_after=1200, retry_base=60)
        self.paths = Source(f"wspr-paths:{square}", "WSPR.live station paths", lambda: api["paths"](square),
                            interval=s.wspr_interval, stale_after=1200, retry_base=60)
        self.sources = [self.direct, self.paths]

    def evidence(self, now: datetime) -> dict:
        ev = gather(None, self.direct.data, self.direct.fetched_at, now, ALL_BANDS)
        ev["contestprop"].update(state="off", reason=None)
        return ev

    @property
    def version(self) -> tuple:
        return tuple(s.version for s in self.sources)


class Hub:
    def __init__(self, settings: Settings) -> None:
        self.settings, self.started = settings, utcnow()
        self.store = Store(settings.data_dir)
        self.client = make_client(settings)
        if settings.demo:
            self.api = demo_sources()
        else:
            cp, ws, noaa = ContestProp(self.client, settings.contestprop_url), WsprDirect(self.client), Noaa(self.client)
            self.api = {"live": cp.live, "status": cp.data_status, "history": cp.history,
                        "bands": ws.bands, "paths": ws.paths, "noaa": noaa.indices}
        self.stations = {q: Station(self, q) for q in settings.squares}
        self.noaa = Source("noaa-indices", "NOAA A index and sunspots", self.api["noaa"],
                           interval=settings.noaa_interval, stale_after=3 * settings.noaa_interval,
                           retry_base=120) if settings.direct_noaa else None
        sources = [s for st in self.stations.values() for s in st.sources] + ([self.noaa] if self.noaa else [])
        self.scheduler = Scheduler(sources, limit=2, idle_after=settings.idle_after,
                                   on_tick=self._drop_visitors)
        self.visitors: dict[str, Visitor] = {}
        self._created: list[float] = []
        self.memo = Memo()

    def _drop_visitors(self) -> None:
        now = time.monotonic()
        for square in [q for q, v in self.visitors.items() if now - v.seen > VISITOR_SECONDS]:
            self.scheduler.remove(self.visitors.pop(square).sources)

    def resolve(self, locator: str | None, follow: bool = False) -> tuple[str, Station | Visitor | None, str]:
        """Find the feeds for a locator. Only the live view may start following a new square."""
        loc = (locator or self.settings.locator).strip().upper()
        try:
            square = normalise_locator4(loc)
        except ValueError as exc:
            raise HTTPException(400, f"Locator not recognised: {exc}") from exc
        st = self.stations.get(square) or self.visitors.get(square)
        if st is None and follow and self.settings.direct_wspr and self.settings.visitor_squares:
            now = time.monotonic()
            self._created = [t for t in self._created if now - t < 60]
            if len(self.visitors) >= self.settings.visitor_squares or len(self._created) >= NEW_SQUARES_PER_MINUTE:
                return loc, None, "busy"
            self._created.append(now)
            st = self.visitors[square] = Visitor(self, square)
            self.scheduler.add(st.sources)
        if isinstance(st, Visitor):
            st.seen = time.monotonic()
        elif st is not None and follow:
            self.scheduler.touch()
        return loc, st, st.coverage if st else "none"

    def _solar(self, now: datetime) -> dict:
        home = self.stations[self.settings.squares[0]]
        return build_solar(home.live.data, self.noaa.data if self.noaa else None, now)

    def _versions(self, st: Station | Visitor | None) -> tuple:
        home = self.stations[self.settings.squares[0]]
        return (st.version if st else (), home.live.version, self.noaa.version if self.noaa else 0)

    def live(self, locator: str | None) -> dict:
        loc, st, coverage = self.resolve(locator, follow=True)

        def make() -> dict:
            now = utcnow()
            ev = st.evidence(now) if st else gather(None, None, None, now)
            if not st:
                ev["contestprop"].update(state="off", reason=None)
            solar = self._solar(now)
            lat, lon = locator_to_latlon(loc)
            grey = build_greyline(lat, lon, now, solar["kp"] or 2.0, ev["rows"])
            paths = st.paths if st else None
            return build_live(loc, coverage, ev, (paths.data or []) if paths else [],
                              paths.fetched_at if paths else None, solar, grey, now)
        body = self.memo.get(("live", loc, coverage, self._versions(st)), 15, make)
        return {**body, **self._envelope(st)}

    def forecast(self, locator: str | None) -> dict:
        loc, st, _ = self.resolve(locator)
        first, history = (st.live or st.direct, st.history) if st else (None, None)
        # Rebuilt every 15 minutes, or once the first evidence arrives, not on every live refresh.
        ready = (first is not None and first.data is not None, history is not None and history.data is not None,
                 self.noaa is not None and self.noaa.data is not None)

        def make() -> dict:
            now = utcnow()
            solar = self._solar(now)
            return build_forecast(loc, now, rows=st.evidence(now)["rows"] if st else {},
                                  history=history.data if history else None, learned=st.pattern if st else {},
                                  sfi=solar["sfi"], kp=solar["kp"], kp_peak=solar["kp_forecast_peak_24h"])
        body = self.memo.get(("forecast", loc, ready), FORECAST_SECONDS, make)
        return {**body, "age_seconds": age_seconds(body["generated_at"]), "refresh_seconds": FORECAST_SECONDS,
                "monitored": st is not None, "demo": self.settings.demo, "version": __version__}

    def _envelope(self, st: Station | Visitor | None) -> dict:
        now, idle = utcnow(), self.scheduler.idle and not isinstance(st, Visitor)
        feeds = self.feeds(st, now, idle)
        # Tells the page to look again soon because a refresh is on its way. A feed with a "detail"
        # is up to date here but behind upstream, so asking sooner would not help.
        pending = any(f["state"] in ("starting", "stale") and not f["consecutive_failures"] and not f["detail"]
                      for f in feeds if f["name"].startswith(("contestprop-live", "wspr-")))
        return {"served_at": now.isoformat(), "version": __version__, "demo": self.settings.demo,
                "feeds": feeds, "refresh_seconds": self.settings.live_interval, "pending": pending}

    def feeds(self, st: Station | Visitor | None, now: datetime, idle: bool) -> list[dict]:
        out = []
        for s in (st.sources if st else []) + ([self.noaa] if self.noaa else []):
            d = s.describe(now, idle)
            d["label"], d["detail"] = s.label, None
            if st and st.live and s is st.live and s.data:
                # ContestProp can answer promptly while its own feeds are behind.
                ev = evidence_state(s.data, now)
                if d["state"] == "live" and ev["state"] != "live":
                    d["state"], d["detail"] = "stale", ev["reason"]
                d["upstream"] = {k: {"health": v.get("health"), "latest": v.get("latest")}
                                 for k, v in (s.data.get("feeds") or {}).items() if isinstance(v, dict)}
            out.append(d)
        return out

    def data_status(self, locator: str | None) -> dict:
        loc, st, coverage = self.resolve(locator)
        now = utcnow()
        feeds = self.feeds(st, now, self.scheduler.idle)
        states = {f["state"] for f in feeds}
        depth = ((st.status.data or {}).get("history_depth") if st and st.status else None) or None
        return {
            "generated_at": now.isoformat(), "version": __version__, "demo": self.settings.demo,
            "locator": loc, "monitored": st is not None, "coverage": coverage,
            "monitored_squares": list(self.stations), "visitor_squares": len(self.visitors),
            "visitor_squares_limit": self.settings.visitor_squares,
            "overall": "starting" if states == {"starting"} else "good" if states <= {"live"} else "degraded",
            "feeds": feeds, "contestprop_history": depth,
            "recorded_pattern_cells": len(st.pattern) if st else 0,
            "idle": self.scheduler.idle, "not_integrated": NOT_INTEGRATED,
        }


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.hub = hub = Hub(settings)
        hub.scheduler.start()
        yield
        await hub.scheduler.stop()
        await hub.client.aclose()
        hub.store.close()

    app = FastAPI(title="HFProp", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    page = (BASE / "templates" / "index.html").read_text(encoding="utf-8").replace("{{version}}", __version__)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'self'")
        response.headers["Cache-Control"] = ("public, max-age=86400" if request.url.path.startswith("/static/")
                                             else "no-store")
        return response

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        logging.getLogger("hfprop").exception("unhandled error on %s", request.url.path)
        return JSONResponse({"detail": "HFProp could not build this response", "time": utcnow().isoformat()}, 500)

    locator_query = Query(None, min_length=4, max_length=8)

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return page

    @app.get("/api/config")
    async def api_config():
        return {"version": __version__, "callsign": settings.callsign, "locator": settings.locator,
                "monitored_squares": list(settings.squares), "demo": settings.demo,
                "worldwide": bool(settings.direct_wspr and settings.visitor_squares),
                "refresh_seconds": settings.live_interval}

    # Handlers are async and only read shared snapshots; upstream calls happen in the scheduler.
    @app.get("/api/live")
    async def api_live(request: Request, locator: str | None = locator_query):
        return JSONResponse(request.app.state.hub.live(locator))

    @app.get("/api/forecast")
    async def api_forecast(request: Request, locator: str | None = locator_query):
        return JSONResponse(request.app.state.hub.forecast(locator))

    @app.get("/api/data-status")
    async def api_data_status(request: Request, locator: str | None = locator_query):
        return JSONResponse(request.app.state.hub.data_status(locator))

    @app.get("/api/health")
    async def api_health(request: Request):
        """Liveness only. An upstream outage must not make a process monitor restart HFProp."""
        hub, now = request.app.state.hub, utcnow()
        home = hub.stations[settings.squares[0]]
        return {"ok": True, "service": "hfprop", "version": __version__, "time": now.isoformat(),
                "uptime_seconds": age_seconds(hub.started, now), "demo": settings.demo,
                "contestprop": home.live.state(now, hub.scheduler.idle),
                "last_live_update": home.live.fetched_at.isoformat() if home.live.fetched_at else None}

    return app


app = create_app()
