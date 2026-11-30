"""In-memory rate limits for the endpoint that spends OpenAI tokens.

Two limits, both configurable (0 disables):
  * per client IP: at most N questions in any rolling 60 seconds,
  * global: at most M questions per UTC day across all clients (a hard ceiling on spend).

State lives in this process, which is fine for the single uvicorn worker this app runs.
With several workers or servers, move it to Redis.
"""
from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Callable


@dataclass
class Decision:
    allowed: bool
    retry_after: int = 0  # seconds
    reason: str = ""


@dataclass
class RateLimiter:
    per_minute: int
    per_day: int
    clock: Callable[[], float] = time.monotonic
    now_utc: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    window_s: float = 60.0
    max_tracked_clients: int = 10_000
    _hits: dict[str, deque] = field(default_factory=dict)
    _day: date | None = None
    _day_count: int = 0

    def check(self, client: str) -> Decision:
        """Record the request if allowed. No awaits inside, so it is atomic under asyncio."""
        now = self.clock()
        utc = self.now_utc()

        if self.per_day > 0:
            if self._day != utc.date():
                self._day, self._day_count = utc.date(), 0
            if self._day_count >= self.per_day:
                midnight = datetime.combine(utc.date() + timedelta(days=1), datetime.min.time(),
                                            timezone.utc)
                return Decision(False, max(1, math.ceil((midnight - utc).total_seconds())),
                                f"The demo has reached its limit of {self.per_day} questions for "
                                "today. It resets at midnight UTC.")

        if self.per_minute > 0:
            hits = self._hits.get(client)
            if hits is None:
                if len(self._hits) >= self.max_tracked_clients:
                    self._prune(now)
                hits = self._hits[client] = deque()
            while hits and now - hits[0] >= self.window_s:
                hits.popleft()
            if len(hits) >= self.per_minute:
                wait = max(1, math.ceil(self.window_s - (now - hits[0])))
                return Decision(False, wait,
                                f"Too many questions: the limit is {self.per_minute} per minute. "
                                f"Try again in {wait}s.")
            hits.append(now)

        if self.per_day > 0:
            self._day_count += 1
        return Decision(True)

    def _prune(self, now: float) -> None:
        for key in [k for k, q in self._hits.items() if not q or now - q[-1] >= self.window_s]:
            del self._hits[key]
