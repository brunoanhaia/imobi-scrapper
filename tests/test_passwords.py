"""Password hashing used by the administrator account."""

from __future__ import annotations

import pytest

from imovel.passwords import PasswordTooShort, hash_password, verify_password


def test_hash_is_salted_and_verifies():
    first = hash_password("correct horse battery staple")
    second = hash_password("correct horse battery staple")

    assert first != second
    assert verify_password("correct horse battery staple", first)
    assert not verify_password("wrong password", first)


def test_short_passwords_are_rejected():
    with pytest.raises(PasswordTooShort):
        hash_password("short")


def test_malformed_hashes_do_not_raise():
    assert not verify_password("anything", "not-a-hash")
    assert not verify_password("anything", "scrypt$1$2$3$bad$hash")
