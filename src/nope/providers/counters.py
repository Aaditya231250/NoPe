from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import Literal

type CounterName = Literal[
    "requests",
    "cache_hits",
    "fixture_calls",
    "paid_calls",
    "external_calls",
    "failures",
]


@dataclass(frozen=True, slots=True)
class GatewayCounterSnapshot:
    requests: int
    cache_hits: int
    fixture_calls: int
    paid_calls: int
    external_calls: int
    failures: int


@dataclass(slots=True)
class GatewayCounters:
    """Small thread-safe counter surface used by offline proof assertions."""

    requests: int = 0
    cache_hits: int = 0
    fixture_calls: int = 0
    paid_calls: int = 0
    external_calls: int = 0
    failures: int = 0
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)

    def increment(self, name: CounterName) -> None:
        with self._lock:
            setattr(self, name, getattr(self, name) + 1)

    def snapshot(self) -> GatewayCounterSnapshot:
        with self._lock:
            return GatewayCounterSnapshot(
                requests=self.requests,
                cache_hits=self.cache_hits,
                fixture_calls=self.fixture_calls,
                paid_calls=self.paid_calls,
                external_calls=self.external_calls,
                failures=self.failures,
            )

