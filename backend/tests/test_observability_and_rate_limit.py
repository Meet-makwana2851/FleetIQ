from fastapi.testclient import TestClient

from app.main import app
from app.observability import MetricsCollector
from app.rate_limit import SlidingWindowRateLimiter


def test_sliding_window_rate_limiter():
    rl = SlidingWindowRateLimiter()
    allowed1, rem1, retry1 = rl.check("ip1", limit=2, window_seconds=60, now=100.0)
    allowed2, rem2, retry2 = rl.check("ip1", limit=2, window_seconds=60, now=101.0)
    allowed3, rem3, retry3 = rl.check("ip1", limit=2, window_seconds=60, now=102.0)

    assert (allowed1, rem1, retry1) == (True, 1, 0)
    assert (allowed2, rem2, retry2) == (True, 0, 0)
    assert allowed3 is False
    assert rem3 == 0
    assert retry3 > 0

    # Window slides past first hit
    allowed4, rem4, _ = rl.check("ip1", limit=2, window_seconds=60, now=161.0)
    assert (allowed4, rem4) == (True, 1)


def test_metrics_collector_and_request_id_header():
    mc = MetricsCollector()
    mc.record(200, 10.0)
    mc.record(429, 2.0)
    mc.record(500, 20.0)
    snap = mc.snapshot()
    assert snap["requests_total"] == 3
    assert snap["rate_limited_total"] == 1
    assert snap["errors_5xx_total"] == 1

    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers.get("X-Request-ID")

    m = client.get("/metrics")
    assert m.status_code == 200
    assert m.json()["requests_total"] >= 1
