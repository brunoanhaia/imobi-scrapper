"""Shared authentication helpers: constant-time secret checks and login throttling."""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

try:  # POSIX; the deployment is Linux, keep a process-local fallback.
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]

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

    def _drop(self, keys: list[str]) -> None:
        for key in keys:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
            self._last_seen.pop(key, None)

    def _prune(self, now: float) -> None:
        """Drop idle buckets and keep the table under ``max_keys``.

        Active lockouts are the one thing an attacker cannot cheaply recreate (they need the
        failed attempts again), so overflow evicts un-locked buckets first.
        """
        stale_after = self.window + self.lockout
        stale = [key for key, seen in self._last_seen.items() if now - seen > stale_after]
        self._drop(stale)
        overflow = len(self._last_seen) - self.max_keys
        if overflow <= 0:
            return
        locked = {key for key, until in self._locked_until.items() if until > now}
        candidates = sorted(
            (item for item in self._last_seen.items() if item[0] not in locked),
            key=lambda item: item[1],
        )
        victims = [key for key, _seen in candidates[:overflow]]
        if len(victims) < overflow:
            # Only lockouts remain: still cap memory, evicting the least recently seen first.
            remaining = sorted(
                (item for item in self._last_seen.items() if item[0] in locked),
                key=lambda item: item[1],
            )
            victims.extend(key for key, _seen in remaining[: overflow - len(victims)])
        self._drop(victims)


class SharedLoginLimiter:
    """File-backed login throttle shared by every worker process.

    The state file lives in ``STATE_DIR`` (the shared volume), is owner-readable only, and is
    protected by an ``flock`` around every read/modify/write.
    """

    def __init__(
        self,
        path: Path,
        attempts: int = 5,
        window: float = 300.0,
        lockout: float = 300.0,
        max_keys: int = 4096,
    ) -> None:
        """Create the state file and configure the budget."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.attempts = attempts
        self.window = window
        self.lockout = lockout
        self.max_keys = max_keys
        handle = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        os.close(handle)
        try:
            self.path.chmod(0o600)
        except OSError:  # pragma: no cover - filesystems without chmod
            pass

    @contextmanager
    def _locked(self) -> Iterator[object]:
        handle = os.fdopen(os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600), "r+", encoding="utf-8")
        try:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield handle
        finally:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()

    @staticmethod
    def _load(handle) -> dict:
        handle.seek(0)
        raw = handle.read()
        try:
            state = json.loads(raw) if raw.strip() else {}
        except (TypeError, ValueError):
            state = {}
        if not isinstance(state, dict):
            state = {}
        state.setdefault("failures", {})
        state.setdefault("locked", {})
        state.setdefault("seen", {})
        return state

    @staticmethod
    def _save(handle, state: dict) -> None:
        handle.seek(0)
        handle.truncate()
        json.dump(state, handle, separators=(",", ":"))
        handle.flush()

    def _prune(self, state: dict, now: float) -> None:
        failures = {
            key: [seen for seen in values if now - seen < self.window]
            for key, values in state["failures"].items()
        }
        state["failures"] = {key: values for key, values in failures.items() if values}
        state["locked"] = {
            key: until for key, until in state["locked"].items() if until > now
        }
        stale = self.window + self.lockout
        state["seen"] = {
            key: seen for key, seen in state["seen"].items() if now - seen <= stale
        }
        overflow = len(state["seen"]) - self.max_keys
        if overflow > 0:
            locked = {key for key, until in state["locked"].items() if until > now}
            candidates = sorted(
                (item for item in state["seen"].items() if item[0] not in locked),
                key=lambda item: item[1],
            )
            victims = [key for key, _seen in candidates[:overflow]]
            if len(victims) < overflow:
                remaining = sorted(
                    (item for item in state["seen"].items() if item[0] in locked),
                    key=lambda item: item[1],
                )
                victims.extend(key for key, _seen in remaining[: overflow - len(victims)])
            for key in victims:
                state["seen"].pop(key, None)
                state["failures"].pop(key, None)
                state["locked"].pop(key, None)

    def locked_for(self, key: str) -> float:
        """Seconds remaining in the lockout (0 when free)."""
        now = time.time()
        with self._locked() as handle:
            state = self._load(handle)
            self._prune(state, now)
            state["seen"][key] = now
            until = float(state["locked"].get(key, 0))
            self._save(handle, state)
        return max(0.0, until - now)

    def register_failure(self, key: str) -> None:
        """Record a failure and arm the lockout when the budget is spent."""
        now = time.time()
        with self._locked() as handle:
            state = self._load(handle)
            self._prune(state, now)
            state["seen"][key] = now
            failures = state["failures"].get(key, [])
            failures.append(now)
            if len(failures) >= self.attempts:
                state["locked"][key] = now + self.lockout
                failures = []
            state["failures"][key] = failures
            self._save(handle, state)

    def reset(self, key: str) -> None:
        """Clear the failures after a successful login."""
        with self._locked() as handle:
            state = self._load(handle)
            state["failures"].pop(key, None)
            state["locked"].pop(key, None)
            state["seen"].pop(key, None)
            self._save(handle, state)
