"""Settings guards for production deployments."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from imovel.config import Settings


def test_public_host_rejects_default_secrets():
    """A public host must not start with the shipped development secrets."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, allowed_hosts="imoveis.example.com")


def test_public_host_accepts_custom_secrets():
    """Custom secrets are accepted once ALLOWED_HOSTS is configured."""
    settings = Settings(
        _env_file=None,
        allowed_hosts="imoveis.example.com",
        admin_password="synthetic-password",  # nosec B106 - test fixture
        admin_secret_key="synthetic-secret-key",  # nosec B105 - test fixture
    )
    assert settings.allowed_hosts == "imoveis.example.com"


def test_insecure_defaults_can_be_opted_into_for_local_development():
    settings = Settings(
        _env_file=None,
        allowed_hosts="localhost",
        allow_insecure_defaults=True,
    )
    assert settings.uses_insecure_defaults is True


def test_strong_secrets_are_not_flagged_as_insecure():
    settings = Settings(
        _env_file=None,
        admin_password="synthetic-password",
        admin_secret_key="synthetic-secret-key",
    )
    assert settings.uses_insecure_defaults is False


def test_empty_secrets_are_rejected_as_insecure():
    settings = Settings(_env_file=None, admin_password="", admin_secret_key="")
    assert settings.has_empty_secrets is True
    assert settings.uses_insecure_defaults is True
