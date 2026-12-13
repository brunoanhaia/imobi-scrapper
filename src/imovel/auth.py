"""Shared authentication helpers: constant-time secret checks and login throttling."""

from __future__ import annotations

import secrets
import threading
import time

# A single user owns the app, so the admin username is the only account worth defending.
MAX_FIELD_LENGTH = 64


def secret_matches(candidate: str | None, expected: str | None) -> bool:
    """Compare two secrets in constant time, tolerating non-ASCII input safely."""
    if candidate is None or expected is None:
        return False
    # ``secrets.compare_digest`` refuses ``str`` values with non-ASCII characters, which would
    # turn a malformed login into a 500. Comparing the UTF-8 bytes keeps it constant time.
    return secrets.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def login_keys(client_host: str | None, username: str) -> tuple[str, ...]:
    """Return the throttle buckets for one attempt: the client IP and the claimed user."""
    user = (username or "").strip().lower()[:MAX_FIELD_LENGTH] or "-"
    return (f"ip:{client_host or 'unknown'}", f"user:{user}")


class LoginLimiter:
    """Process-local failed-login throttle: N failures in a window, then a lockout.

    Two buckets are used per attempt (IP and username), so rotating ``X-Forwarded-For`` does
    not bypass the per-account budget. The table is pruned and capped to avoid unbounded
    memory growth when an attacker sends arbitrary usernames or spoofed addresses.
    """

    def __init__(
        self,
        attempts: int = 5,
        window: float = 300.0,
        lockout: float = 300.0,
        max_keys: int = 4096,
    ) -> None:
        """Configure the failure budget, the lockout and the key cap."""
        self.attempts = attempts
        self.window = window
        self.lockout = lockout
        self.max_keys = max_keys
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._last_seen: dict[str, float] = {}
        self._lock = threading.Lock()

    def locked_for(self, key: str) -> float:
        """Seconds remaining in the lockout (0 when the key is free)."""
        now = time.monotonic()
        with self._lock:
            self._last_seen[key] = now
            self._prune(now)
            until = self._locked_until.get(key)
            if until is None:
                return 0.0
            if until <= now:
                self._locked_until.pop(key, None)
                return 0.0
            return until - now

    def register_failure(self, key: str) -> None:
        """Record a failed attempt and start the lockout once the budget is spent."""
        now = time.monotonic()
        with self._lock:
            self._last_seen[key] = now
            self._prune(now)
            failures = [at for at in self._failures.get(key, []) if now - at < self.window]
            failures.append(now)
            if len(failures) >= self.attempts:
                self._locked_until[key] = now + self.lockout
                failures = []
            self._failures[key] = failures

    def reset(self, key: str) -> None:
        """Clear the failures after a successful login."""
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
            self._last_seen.pop(key, None)

    def _prune(self, now: float) -> None:
        """Drop idle buckets and keep the table under ``max_keys``."""
        stale_after = self.window + self.lockout
        stale = [key for key, seen in self._last_seen.items() if now - seen > stale_after]
        for key in stale:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
            self._last_seen.pop(key, None)
        overflow = len(self._last_seen) - self.max_keys
        if overflow <= 0:
            return
        oldest = sorted(self._last_seen.items(), key=lambda item: item[1])[:overflow]
        for key, _seen in oldest:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
            self._last_seen.pop(key, None)
