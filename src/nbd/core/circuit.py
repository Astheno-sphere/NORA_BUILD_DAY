"""Circuit breaker for live connectors (production pattern, adapted).

After N consecutive live failures a connector stops hammering the endpoint
for a cooldown window and serves cache/synthetic instead. State is in-memory
per process; the venue laptop never waits on a dead API twice.
Provenance: pattern from FareedKhan-dev/production-grade-agentic-system
(service layer / circuit breaking), re-implemented for nbd, 2026-12-06.
"""
from __future__ import annotations
import time


class Circuit:
    def __init__(self, fail_threshold: int = 3, cooldown_s: float = 300.0):
        self.fail_threshold = fail_threshold
        self.cooldown_s = cooldown_s
        self._fails: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}

    def allow(self, key: str) -> bool:
        opened = self._opened_at.get(key)
        if opened is None:
            return True
        if time.monotonic() - opened >= self.cooldown_s:
            self._opened_at.pop(key, None)
            self._fails[key] = 0
            return True
        return False

    def record_failure(self, key: str) -> None:
        self._fails[key] = self._fails.get(key, 0) + 1
        if self._fails[key] >= self.fail_threshold:
            self._opened_at[key] = time.monotonic()

    def record_success(self, key: str) -> None:
        self._fails[key] = 0
        self._opened_at.pop(key, None)


CIRCUIT = Circuit()
