from datetime import datetime, timezone
import json
import logging
from threading import Lock

logger = logging.getLogger("fleetiq.access")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


class MetricsCollector:
    """In-process operational request and latency counters."""

    def __init__(self) -> None:
        self._lock = Lock()
        self.requests_total = 0
        self.errors_5xx_total = 0
        self.rate_limited_total = 0
        self.total_duration_ms = 0.0

    def record(self, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self.requests_total += 1
            self.total_duration_ms += duration_ms
            if status_code >= 500:
                self.errors_5xx_total += 1
            if status_code == 429:
                self.rate_limited_total += 1

    def snapshot(self) -> dict:
        with self._lock:
            avg = round(self.total_duration_ms / self.requests_total, 2) if self.requests_total else 0.0
            return {
                "requests_total": self.requests_total,
                "errors_5xx_total": self.errors_5xx_total,
                "rate_limited_total": self.rate_limited_total,
                "avg_latency_ms": avg,
            }


metrics_collector = MetricsCollector()


def log_request(request_id: str, method: str, path: str, status_code: int, duration_ms: float, client_ip: str) -> None:
    """Emit a structured JSON access log entry without sensitive headers or payloads."""
    payload = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "request_id": request_id,
        "method": method,
        "path": path,
        "status_code": status_code,
        "duration_ms": round(duration_ms, 2),
        "client_ip": client_ip,
    }
    logger.info(json.dumps(payload))
