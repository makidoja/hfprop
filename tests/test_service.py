import asyncio
from datetime import datetime, timedelta, timezone
import time

from fastapi.testclient import TestClient
import httpx
import pytest

from app import main as hfprop
from app.cache import Scheduler, Source, utcnow
from app.config import Settings
from app.shared_data import ContestProp
from app.store import Store
from tests import replay


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hfprop, "demo_sources", replay.sources)
    with TestClient(hfprop.create_app(Settings(demo=True, data_dir=tmp_path))) as c:
        for _ in range(100):
            if not c.get("/api/live").json()["pending"]:
                break
            time.sleep(0.05)
        yield c


def test_endpoints(client):
    live = client.get("/api/live").json()
    assert live["locator"] == "IO92VU" and live["monitored"] and live["evidence"]["contestprop"]["state"] == "live"
    assert {"generated_at", "served_at", "feeds"} <= live.keys()
    f = client.get("/api/forecast").json()
    assert set(f["windows"]) == {"1", "3", "6", "12"} and f["age_seconds"] is not None
    s = client.get("/api/data-status").json()
    assert s["overall"] == "good" and len(s["not_integrated"]) == 4
    assert client.get("/api/health").json()["ok"] is True
    page = client.get("/")
    assert "{{version}}" not in page.text and "default-src 'self'" in page.headers["content-security-policy"]


def test_errors_are_clear(client):
    r = client.get("/api/live?locator=ZZ99")
    assert r.status_code == 400 and "Locator not recognised" in r.json()["detail"]
    assert client.get("/api/live?locator=IO92VUXXX").status_code == 422


def test_visitor_square_is_followed_without_contestprop(client):
    hub = client.app.state.hub
    contest = [x for x in hub.scheduler.sources if x.name.startswith("contestprop")]
    d = client.get("/api/live?locator=PM95").json()
    assert d["coverage"] == "wspr" and d["monitored"] and d["pending"]
    for _ in range(100):
        d = client.get("/api/live?locator=PM95vq").json()  # same square, so the same collection
        if not d["pending"]:
            break
        time.sleep(0.05)
    assert {f["name"] for f in d["feeds"]} == {"wspr-bands:PM95", "wspr-paths:PM95", "noaa-indices"}
    assert next(b for b in d["bands"] if b["band"] == 40)["wspr"] > 0
    assert d["solar"]["items"][0]["value"] == 106 and list(hub.visitors) == ["PM95"]
    assert [x for x in hub.scheduler.sources if x.name.startswith("contestprop")] == contest


def test_visitor_squares_are_limited_and_dropped(client, monkeypatch):
    hub = client.app.state.hub
    base = len(hub.scheduler.sources)
    squares = [f"PM{n}" for n in range(10, 10 + hfprop.NEW_SQUARES_PER_MINUTE)]
    assert all(client.get(f"/api/live?locator={q}").json()["coverage"] == "wspr" for q in squares)
    assert client.get("/api/live?locator=JN58").json()["coverage"] == "busy"           # too many this minute
    hub._created.clear()
    for n in range(20, 20 + hub.settings.visitor_squares):
        client.get(f"/api/live?locator=QM{n}")
        hub._created.clear()
    assert len(hub.visitors) == hub.settings.visitor_squares
    assert len(hub.scheduler.sources) == base + 2 * len(hub.visitors)
    assert client.get("/api/live?locator=JN58").json()["coverage"] == "busy"           # every place taken
    assert client.get("/api/live?locator=PM10").json()["coverage"] == "wspr"           # already followed
    assert client.get("/api/live").json()["coverage"] == "full"                        # home is never refused
    for v in hub.visitors.values():
        v.seen -= hfprop.VISITOR_SECONDS + 1
    client.get("/api/live?locator=PM10")
    hub._drop_visitors()
    assert list(hub.visitors) == ["PM10"] and len(hub.scheduler.sources) == base + 2


def test_forecast_and_status_do_not_start_a_square(client):
    assert client.get("/api/forecast?locator=JN58").json()["monitored"] is False
    assert client.get("/api/data-status?locator=JN58").json()["coverage"] == "none"
    assert not client.app.state.hub.visitors


def test_many_browsers_make_one_upstream_request(client):
    src = client.app.state.hub.stations["IO92"].live
    before = src.version
    for _ in range(50):
        client.get("/api/live")
    assert src.version == before


def test_memory_cache_is_bounded(client):
    for a in "ABCDEFGHIJKLMNOPQR":
        for n in "0123":
            client.get(f"/api/live?locator={a}O9{n}")
    assert len(client.app.state.hub.memo._items) <= client.app.state.hub.memo.size


def test_only_two_squares_allowed():
    assert Settings(extra_squares="JO01").squares == ("IO92", "JO01")
    with pytest.raises(ValueError):
        Settings(extra_squares="JO01,JO02")


def test_stale_upstream_does_not_trigger_fast_polling(client):
    client.app.state.hub.stations["IO92"].live.data["source"] = "cached"
    d = client.app.state.hub._envelope(client.app.state.hub.stations["IO92"])
    assert d["feeds"][0]["state"] == "stale" and d["feeds"][0]["detail"] and not d["pending"]


def test_failure_keeps_last_good_and_backs_off():
    calls = []

    async def fetch():
        calls.append(1)
        if len(calls) in (2, 3, 4):
            raise httpx.ConnectError("refused")
        return len(calls)

    async def go():
        s = Source("x", "x", fetch, interval=60, stale_after=300, retry_base=20)
        assert s.state() == "starting"
        await s.refresh()
        delays = []
        for _ in range(3):
            assert not await s.refresh()
            delays.append(s.delay(False))
        assert s.data == 1 and delays == [20, 40, 80] and "refused" in s.last_error
        assert s.state() == "live" and s.state(utcnow() + timedelta(minutes=6)) == "stale"
        s.failures = 50
        assert s.delay(False) == 900
        s.failures = 0
        assert await s.refresh() and s.data == 5 and s.delay(False) == 60 and s.last_error is None
    asyncio.run(go())


def test_concurrency_limit():
    live, peak = 0, 0

    async def fetch():
        nonlocal live, peak
        live += 1
        peak = max(peak, live)
        await asyncio.sleep(0.03)
        live -= 1

    async def go():
        sch = Scheduler([Source(str(i), "", fetch, interval=60, stale_after=60) for i in range(8)], limit=2)
        sch.start()
        await asyncio.sleep(0.3)
        await sch.stop()
        assert all(s.fetched_at for s in sch.sources)
    asyncio.run(go())
    assert peak == 2


def test_contestprop_client_only_uses_safe_routes():
    seen = []

    def handler(req):
        seen.append((req.method, req.url.path, dict(req.url.params)))
        body = {"bands": [], "regions": [], "openings": [], "feeds": {}, "greyline": {}, "hours": []}
        return httpx.Response(200, json=body)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            cp = ContestProp(c, "http://cp")
            assert "greyline" not in await cp.live("IO92")
            await cp.data_status("IO92")
            await cp.history("IO92")
    asyncio.run(go())
    assert {m for m, _, _ in seen} == {"GET"}
    assert [p for _, p, _ in seen] == ["/api/live", "/api/live/matrix", "/api/data-status", "/api/history"]
    assert seen[0][2] == {"locator": "IO92"}


@pytest.mark.parametrize("status,stamp,expected", [(200, "T1", 1), (404, "T1", 0), (200, "T0", 0), (500, "T1", 0)])
def test_matrix_is_optional_and_must_match_the_snapshot(status, stamp, expected):
    def handler(req):
        if req.url.path.endswith("matrix"):
            return httpx.Response(status, json={"generated_at": stamp, "cells": [{"band": 15, "region": "JAPAN"}]})
        return httpx.Response(200, json={"generated_at": "T1", "bands": [], "regions": [], "openings": [], "feeds": {}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            assert len((await ContestProp(c, "http://cp").live("IO92"))["matrix"]) == expected
    asyncio.run(go())


def test_unexpected_contestprop_shape_is_an_error():
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"bands": []}))) as c:
            with pytest.raises(ValueError, match="missing 'regions'"):
                await ContestProp(c, "http://cp").live("IO92")
    asyncio.run(go())


def test_pattern_store_is_bounded_and_counts_days(tmp_path):
    st = Store(tmp_path)
    row = {"count": 5, "stale": False, "score": 60.0}
    t = datetime(2026, 12, 1, 10, 5, tzinfo=timezone.utc)
    for day in range(4):
        for minute in (0, 1, 2):
            st.observe("IO92", {(20, "JAPAN"): row, (15, "JAPAN"): {**row, "stale": True}}, t + timedelta(days=day, minutes=minute))
    st.observe("IO92", {}, t + timedelta(days=5))
    assert st.pattern("IO92") == {(20, "JAPAN", 10): (pytest.approx(60.0), 4)}
    st.save("history:IO92", {"hours": [1]}, t)
    st.close()
    st = Store(tmp_path)
    assert st.load("history:IO92") == ({"hours": [1]}, t)
    st.close()
