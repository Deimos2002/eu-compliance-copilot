"""Per-client rate limiting for the public endpoint.

The paid answer model has one daily token budget for everyone (copilot.llm.BudgetedLLM); without a per-client
limit, a single visitor could spend it and leave everyone else with the fallback model. Sliding windows per
client, in memory: the app runs a single replica (infra/main.bicep, maxReplicas 1), so no shared store is needed.

Privacy: clients are keyed by a salted hash of their IP address, kept in memory only and never logged.
"""
from __future__ import annotations

import hashlib
import ipaddress
import os
import secrets
import threading
import time
from collections import deque

_SALT = secrets.token_bytes(16)  # per process: hashes cannot be linked across restarts


def client_ip(forwarded_for: str | None, peer: str | None) -> str:
    """The visitor's address as seen by the first proxy.

    Behind Azure Container Apps the TCP peer is one of several internal proxies (100.100.x.x), and the last
    X-Forwarded-For entries are internal hops too, so neither identifies the visitor. Proxies append to the
    header, so the rightmost public address is the one the edge proxy saw; anything a client forges sits to
    its left and is ignored."""
    for part in reversed((forwarded_for or "").split(",")):
        try:
            addr = ipaddress.ip_address(part.strip())
        except ValueError:
            continue
        if addr.is_global:
            return str(addr)
    return peer or "unknown"


def client_key(forwarded_for: str | None, peer: str | None) -> str:
    return hashlib.sha256(_SALT + client_ip(forwarded_for, peer).encode()).hexdigest()[:16]


class RateLimiter:
    """Allow at most ``limit`` events per ``window_s`` seconds per key (``limit`` 0 disables the window)."""

    def __init__(self, windows: list[tuple[int, float]], clock=time.monotonic):
        self.windows = [(limit, window) for limit, window in windows if limit > 0]
        self.clock = clock
        self._events: dict[str, deque] = {}
        self._lock = threading.Lock()
        self._last_sweep = clock()

    def check(self, key: str) -> float:
        """Record an event and return 0, or return the seconds to wait (the event is then not recorded)."""
        if not self.windows:
            return 0.0
        now = self.clock()
        longest = max(window for _, window in self.windows)
        with self._lock:
            events = self._events.setdefault(key, deque())
            while events and now - events[0] >= longest:
                events.popleft()
            for limit, window in self.windows:
                recent = [t for t in events if now - t < window]
                if len(recent) >= limit:
                    return round(window - (now - recent[0]), 1)
            events.append(now)
            if now - self._last_sweep > longest:  # forget idle clients
                self._events = {k: q for k, q in self._events.items() if q and now - q[-1] < longest}
                self._last_sweep = now
        return 0.0


def from_env() -> RateLimiter:
    """RATE_LIMIT_PER_MINUTE (default 5) and RATE_LIMIT_PER_DAY (default 25) questions per client; 0 disables."""
    return RateLimiter([(int(os.environ.get("RATE_LIMIT_PER_MINUTE", "5")), 60.0),
                        (int(os.environ.get("RATE_LIMIT_PER_DAY", "25")), 86_400.0)])
