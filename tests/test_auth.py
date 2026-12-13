"""Shared authentication helpers: constant-time comparison and login throttling."""

from __future__ import annotations

from imovel.auth import LoginLimiter, login_keys, secret_matches


def test_secret_matches_handles_non_ascii_without_raising():
    assert secret_matches("usuário", "admin") is False
    assert secret_matches("senha", "senha") is True
    assert secret_matches(None, "x") is False


def test_login_keys_include_the_ip_and_the_claimed_user():
    assert login_keys("10.0.0.1", " Admin ") == ("ip:10.0.0.1", "user:admin")


def test_rotating_ips_does_not_evade_the_user_bucket():
    """The per-account bucket stops brute force even when every request spoofs a new IP."""
    limiter = LoginLimiter(attempts=5, window=300, lockout=300)
    for index in range(5):
        for key in login_keys(f"10.9.9.{index}", "admin"):
            limiter.register_failure(key)

    assert limiter.locked_for("user:admin") > 0
    assert limiter.locked_for("ip:10.9.9.0") == 0


def test_successful_login_resets_both_buckets():
    limiter = LoginLimiter(attempts=2, window=300, lockout=300)
    keys = login_keys("10.0.0.1", "admin")
    for key in keys:
        limiter.register_failure(key)
    for key in keys:
        limiter.reset(key)

    assert limiter.locked_for(keys[0]) == 0
    assert limiter.locked_for(keys[1]) == 0


def test_the_table_is_capped():
    limiter = LoginLimiter(max_keys=2)
    for index in range(10):
        limiter.register_failure(f"ip:10.0.0.{index}")

    assert len(limiter._last_seen) <= 2


def test_capacity_pruning_keeps_an_active_lockout():
    """Flooding usernames must not evict the locked ``user:admin`` bucket."""
    limiter = LoginLimiter(attempts=5, max_keys=2)
    for _ in range(5):
        limiter.register_failure("user:admin")
    assert limiter.locked_for("user:admin") > 0

    for index in range(10):
        limiter.register_failure(f"ip:10.0.0.{index}")

    assert limiter.locked_for("user:admin") > 0


def test_capacity_pruning_keeps_a_shared_lockout(tmp_path):
    from imovel.auth import SharedLoginLimiter

    limiter = SharedLoginLimiter(tmp_path / "limiter.json", attempts=5, max_keys=2)
    for _ in range(5):
        limiter.register_failure("user:admin")
    assert limiter.locked_for("user:admin") > 0

    for index in range(10):
        limiter.register_failure(f"ip:10.0.0.{index}")

    assert limiter.locked_for("user:admin") > 0


def test_shared_limiter_is_visible_across_instances(tmp_path):
    from imovel.auth import SharedLoginLimiter

    path = tmp_path / "limiter.json"
    first = SharedLoginLimiter(path, attempts=2, window=300, lockout=300)
    second = SharedLoginLimiter(path, attempts=2, window=300, lockout=300)

    first.register_failure("ip:10.0.0.1")
    first.register_failure("ip:10.0.0.1")
    assert second.locked_for("ip:10.0.0.1") > 0

    second.reset("ip:10.0.0.1")
    assert first.locked_for("ip:10.0.0.1") == 0
