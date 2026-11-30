from datetime import datetime, timezone

import httpx
import pytest

from app import main
from app.config import Settings
from app.ratelimit import RateLimiter


class FakeClock:
    def __init__(self):
        self.t = 1000.0
        self.utc = datetime(2026, 12, 1, 23, 59, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.t

    def now_utc(self):
        return self.utc


def make(per_minute, per_day):
    clock = FakeClock()
    return RateLimiter(per_minute=per_minute, per_day=per_day, clock=clock, now_utc=clock.now_utc), clock


def test_per_ip_rolling_window():
    rl, clock = make(per_minute=3, per_day=0)
    assert all(rl.check("a").allowed for _ in range(3))
    d = rl.check("a")
    assert not d.allowed and d.retry_after == 60 and "3 per minute" in d.reason
    assert rl.check("b").allowed  # other clients unaffected
    clock.t += 59.5
    assert not rl.check("a").allowed  # oldest hit still inside the window
    clock.t += 0.5
    assert rl.check("a").allowed  # oldest hit expired


def test_rejected_requests_do_not_extend_the_window():
    rl, clock = make(per_minute=1, per_day=0)
    assert rl.check("a").allowed
    for _ in range(5):
        clock.t += 10
        assert not rl.check("a").allowed
    clock.t += 10  # 60s after the only accepted hit
    assert rl.check("a").allowed


def test_daily_cap_is_global_and_resets_at_utc_midnight():
    rl, clock = make(per_minute=0, per_day=2)
    assert rl.check("a").allowed and rl.check("b").allowed
    d = rl.check("c")
    assert not d.allowed and d.retry_after == 60 and "midnight UTC" in d.reason
    clock.utc = datetime(2026, 12, 2, 0, 0, 1, tzinfo=timezone.utc)
    assert rl.check("c").allowed


def test_daily_cap_not_consumed_by_per_ip_rejections():
    rl, _ = make(per_minute=1, per_day=2)
    assert rl.check("a").allowed
    assert not rl.check("a").allowed  # per-IP rejection
    assert rl.check("b").allowed  # still had 1 daily slot left
    assert not rl.check("c").allowed


def test_zero_disables_both_limits():
    rl, _ = make(per_minute=0, per_day=0)
    assert all(rl.check("a").allowed for _ in range(1000))


def test_idle_clients_are_pruned():
    rl, clock = make(per_minute=5, per_day=0)
    rl.max_tracked_clients = 3
    for ip in ("a", "b", "c"):
        rl.check(ip)
    clock.t += 61
    rl.check("d")
    assert set(rl._hits) == {"d"}


# ---------------------------------------------------------------- endpoint
@pytest.fixture
def api(monkeypatch):
    async def fake_run_question(ctx, question):
        yield "done", {"request_id": "x"}

    monkeypatch.setattr(main, "run_question", fake_run_question)

    class Ctx:
        settings = Settings(openai_api_key="sk-test", rate_limit_per_minute=2, daily_question_limit=0)

    main.app.state.ctx = Ctx()
    main.app.state.limiter = RateLimiter(per_minute=2, per_day=0)
    transport = httpx.ASGITransport(app=main.app, client=("203.0.113.7", 1234))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.asyncio
async def test_endpoint_returns_429_with_retry_after(api):
    async with api as client:
        body = {"question": "how many orders?"}
        assert (await client.post("/api/query", json=body)).status_code == 200
        assert (await client.post("/api/query", json=body)).status_code == 200
        r = await client.post("/api/query", json=body)
        assert r.status_code == 429
        assert int(r.headers["retry-after"]) >= 1
        assert "per minute" in r.json()["detail"]


@pytest.mark.asyncio
async def test_spoofed_forwarded_for_is_ignored_by_default(api):
    async with api as client:
        body = {"question": "how many orders?"}
        for i in range(2):
            await client.post("/api/query", json=body, headers={"X-Forwarded-For": f"10.0.0.{i}"})
        r = await client.post("/api/query", json=body, headers={"X-Forwarded-For": "10.0.0.99"})
        assert r.status_code == 429  # all three counted against the real client IP


@pytest.mark.asyncio
async def test_invalid_requests_do_not_use_quota(api):
    async with api as client:
        for _ in range(5):
            assert (await client.post("/api/query", json={"question": "x"})).status_code == 422
        assert (await client.post("/api/query", json={"question": "how many orders?"})).status_code == 200
