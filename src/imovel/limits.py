"""Column-domain clamps and truncation for scraped values.

SQLite accepts arbitrary text/numbers, but Postgres enforces ``VARCHAR(n)`` and
``NUMERIC(p, s)``. Portals occasionally publish absurd values (a 1,000,000 m² house, a
10-billion condo fee, a 300-character advertiser), which would abort a whole source run with
``StringDataRightTruncation``/``NumericValueOutOfRange``. Keep every value inside the model
domain at the boundary.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal, InvalidOperation

MONEY_MAX = Decimal("9999999999.99")  # Numeric(12, 2)
AREA_MAX = Decimal("999999.99")  # Numeric(8, 2)
COUNT_MAX = 100
STRING_LIMITS = {
    "source_id": 64,
    "external_id": 120,
    "property_type": 30,
    "city": 120,
    "neighborhood": 120,
    "advertiser": 200,
    "source_name": 200,
    "source_type": 40,
}


def validate_external_id(value: object) -> str | None:
    """Keep a short id, or hash a long one so a single item cannot abort the source."""
    if value is None:
        return None
    identifier = str(value)
    limit = STRING_LIMITS["external_id"]
    if len(identifier) > limit:
        digest = hashlib.sha1(  # nosec B324 - non-security identity hash
            identifier.encode("utf-8"), usedforsecurity=False
        ).hexdigest()
        return f"sha1:{digest}"
    return identifier


def truncate(value: object, limit: int) -> object:
    """Return ``value`` as text capped at ``limit`` characters (``None`` stays ``None``)."""
    if value is None:
        return None
    return str(value)[:limit]


def _decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def clamp_money(value: object) -> Decimal | None:
    """Drop non-positive/non-finite money values and cap them at ``MONEY_MAX``."""
    number = _decimal(value)
    if number is None or not number.is_finite() or number <= 0:
        return None
    return min(number, MONEY_MAX)


def clamp_area(value: object) -> Decimal | None:
    """Drop non-positive/non-finite areas and cap them at ``AREA_MAX``."""
    number = _decimal(value)
    if number is None or not number.is_finite() or number <= 0:
        return None
    return min(number, AREA_MAX)


def clamp_count(value: object) -> int | None:
    """Drop negative counts and cap them at ``COUNT_MAX``."""
    if value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number < 0:
        return None
    return min(number, COUNT_MAX)


def clamp_price(value: object) -> Decimal:
    """Clamp a search-criteria price to ``[0, MONEY_MAX]`` (``0`` is a valid minimum)."""
    number = _decimal(value)
    if number is None or not number.is_finite() or number < 0:
        return Decimal("0")
    return min(number, MONEY_MAX)
