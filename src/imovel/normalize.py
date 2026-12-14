"""Text/number normalization helpers shared by every scraper type."""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import cast
from urllib.parse import urljoin, urlsplit

_SPACES = re.compile(r"\s+")
_NUMBER = re.compile(r"-?\d[\d.,]*")
_HTTP_PREFIX = "http://"
_HTTPS_PREFIX = "https://"

PROPERTY_TYPE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("house", ("casa", "sobrado", "residencia", "residencial unifamiliar", "chalet")),
    ("apartment", ("apartamento", "apto", "apt", "cobertura", "flat", "studio", "loft", "garden")),
    ("land", ("terreno", "lote", "gleba")),
    ("farm", ("chacara", "sitio", "fazenda", "rural", "haras")),
    ("commercial", ("comercial", "sala", "loja", "galpao", "galpão", "ponto", "predio", "prédio")),
)

SCHEMA_TYPE_MAP = {
    "SingleFamilyResidence": "house",
    "House": "house",
    "Apartment": "apartment",
    "ApartmentComplex": "apartment",
    "Residence": "house",
    "Place": None,
}


def normal_key(text: str | None) -> str:
    """Lowercase, unaccented, single-spaced version of ``text`` (for comparisons)."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _SPACES.sub(" ", ascii_text).strip().lower()


def clean_text(text: str | None) -> str:
    if not text:
        return ""
    return _SPACES.sub(" ", str(text).replace("\xa0", " ")).strip()


_HTML_TAG = re.compile(r"<[^>]+>")


def strip_html(text: str | None) -> str:
    """Remove tags and decode entities from snippet descriptions."""
    if not text:
        return ""
    return clean_text(html.unescape(_HTML_TAG.sub(" ", str(text))))


def title_case(text: str | None) -> str:
    text = clean_text(text)
    if not text:
        return ""
    if text.isupper() or text.islower():
        return " ".join(
            word if len(word) <= 2 and word.islower() else word.capitalize()
            for word in text.split(" ")
        )
    return text


def parse_decimal(value: str | int | float | Decimal | None, *, area: bool = False) -> Decimal | None:
    """Parse Brazilian formatted numbers: ``R$ 1.250.000,00``, ``350.000``, ``1250000``."""
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, (int, float)):
        number = Decimal(str(value))
        return number if number.is_finite() else None

    number = _decimal_from_text(value, area)
    return number if number is not None and number.is_finite() else None


def _decimal_from_text(value: object, area: bool) -> Decimal | None:
    text = clean_text(str(value)).replace("R$", "").replace("\xa0", " ").strip()
    match = _NUMBER.search(text)
    if not match:
        return None
    raw = match.group(0).rstrip(".,")
    try:
        return Decimal(_clean_number(raw, area=area))
    except InvalidOperation:
        return None


def _is_grouping(groups: list[str], area: bool) -> bool:
    if len(groups) > 2:
        return True
    if len(groups) != 2 or len(groups[1]) != 3 or len(groups[0]) > 3:
        return False
    if groups[0] == "0":
        return False
    return not area


def _normalize_separators(raw: str, area: bool) -> str:
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            return raw.replace(".", "").replace(",", ".")
        return raw.replace(",", "")
    if "," in raw:
        groups = raw.split(",")
        return "".join(groups) if _is_grouping(groups, area) else raw.replace(",", ".")
    if "." in raw:
        groups = raw.split(".")
        return "".join(groups) if _is_grouping(groups, False) else raw
    return raw


def _clean_number(raw: str, *, area: bool = False) -> str:
    """Turn a Brazilian/ISO formatted number into something ``Decimal`` accepts."""
    raw = raw.strip().rstrip(".,")
    if not raw:
        raise InvalidOperation
    negative = raw.startswith("-")
    if negative:
        raw = raw[1:]
    raw = _normalize_separators(raw, area)
    return ("-" if negative else "") + raw

def parse_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    match = re.search(r"-?\d+", str(value))
    return int(match.group(0)) if match else None


def parse_area(value: object) -> Decimal | None:
    """Parse ``125m²``, ``47 m2``, ``1.200`` into a Decimal of square meters."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float, Decimal)):
        return parse_decimal(value)
    text = clean_text(str(value))
    text = re.sub(r"(?i)(m²|m2|metros? quadrados?)", "", text).strip()
    return parse_decimal(text, area=True)


def _needle_position(key: str, needle: str) -> int | None:
    """Position of ``needle`` as a whole word, so ``apt`` does not match ``adaptada``."""
    match = re.search(rf"\b{re.escape(normal_key(needle))}\b", key)
    return match.start() if match else None


def guess_property_type(*candidates: str | None) -> str | None:
    """Pick the type named first in the text, ignoring location-only needles."""
    for candidate in candidates:
        key = normal_key(candidate)
        if not key:
            continue
        best: tuple[int, int, str] | None = None
        for order, (property_type, needles) in enumerate(PROPERTY_TYPE_RULES):
            positions = [
                position
                for needle in needles
                if (position := _needle_position(key, needle)) is not None
            ]
            if positions:
                candidate_rank = (min(positions), order, property_type)
                if best is None or candidate_rank < best:
                    best = candidate_rank
        if best is not None:
            return best[2]
    return None


def property_type_from_schema(schema_type: str | list[str] | None) -> str | None:
    if not schema_type:
        return None
    types = schema_type if isinstance(schema_type, list) else [schema_type]
    for entry in types:
        if isinstance(entry, str) and entry in SCHEMA_TYPE_MAP:
            return SCHEMA_TYPE_MAP[entry]
    return None


LAND_AREA_PATTERNS = (
    re.compile(
        r"(?i)(?:terreno|lote)\s+(?:de\s+)?(\d[\d.,]*)\s*m(?:²|2|ts|etros)?(?!\w)"
    ),
    re.compile(r"(?i)(\d[\d.,]*)\s*m(?:²|2|ts)?\s+(?:de\s+)?(?:terreno|lote)"),
)
USABLE_AREA_PATTERNS = (
    re.compile(
        r"(?i)(?:área\s+construída|area\s+construida|área\s+útil|area\s+util|construção|construcao)"
        r"\s+(?:de\s+)?(\d[\d.,]*)\s*m(?:²|2|ts|etros)?(?!\w)"
    ),
    re.compile(
        r"(?i)(\d[\d.,]*)\s*m(?:²|2|ts)?\s+(?:de\s+)?(?:área\s+)?"
        r"(?:constru[ií]d[oa]s?|útil|util)"
    ),
)


def _first_match(patterns: tuple[re.Pattern[str], ...], text: str) -> Decimal | None:
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            value = next((group for group in match.groups() if group), None)
            if value:
                return parse_area(value)
    return None


def parse_areas_from_text(text: str | None) -> tuple[Decimal | None, Decimal | None]:
    """Extract ``(usable_area, land_area)`` from free text such as a listing description."""
    # Portals often expose only one structured area, so the other one has to come from prose:
    # ``"casa com 120m² construídos em terreno de 250m²"``.
    if not text:
        return None, None
    raw = str(text)
    return _first_match(USABLE_AREA_PATTERNS, raw), _first_match(LAND_AREA_PATTERNS, raw)


def city_from_region(region: str | None) -> str | None:
    """``"Rio Claro, SP"`` -> ``"Rio Claro"``."""
    if not region:
        return None
    return title_case(clean_text(region).split(",")[0])


def same_city(candidate: str | None, expected: str | None) -> bool:
    if not expected:
        return True
    return normal_key(candidate) == normal_key(expected)


def absolute_url(base: str | None, value: str | None) -> str | None:
    """Resolve a possibly-relative URL against the source host, keeping only http(s)."""
    if not value:
        return None
    candidate = str(value).strip()
    if not candidate or candidate.lower().startswith("data:"):
        return None
    if candidate.startswith("//"):
        candidate = f"https:{candidate}"
        base_url = ""
    else:
        base_url = f"{base.rstrip('/')}/" if base else ""
    try:
        resolved = urljoin(base_url, candidate)
        parts = urlsplit(resolved)
    except ValueError:
        return None
    if not parts.netloc or parts.scheme not in {"http", "https"}:
        return None
    return resolved if resolved.startswith((_HTTP_PREFIX, _HTTPS_PREFIX)) else None


def absolute_image_url(base: str | None, value: str | None) -> str | None:
    """Resolve a photo URL and upgrade plain HTTP to HTTPS for the image proxy."""
    resolved = absolute_url(base, value)
    if resolved and resolved.startswith(_HTTP_PREFIX):
        return _HTTPS_PREFIX + resolved[len(_HTTP_PREFIX) :]
    return resolved


def content_hash(**fields: object) -> str:
    payload = "|".join(f"{key}={fields[key]}" for key in sorted(fields))
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    return hashlib.sha1(payload.encode("utf-8"), usedforsecurity=False).hexdigest()


def external_id_from_url(url: str) -> str:
    match = re.search(r"[-/]id-(\d+)", url)
    if match:
        return match.group(1)
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    return hashlib.sha1(url.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


def _bucket(value: Decimal, step: int) -> int:
    return int((Decimal(value) / step).to_integral_value(rounding="ROUND_HALF_UP") * step)


def build_group_key(
    neighborhood: str | None,
    property_type: str | None,
    bedrooms: int | None,
    area: Decimal | None,
    price: Decimal | None,
) -> str | None:
    """Conservative cross-source fingerprint for the same listing in several agencies."""
    # Buckets absorb small editorial differences (area ±2.5 m², price ±2.5k) while keeping
    # different properties in the same neighborhood apart. Requires area and price, because
    # without them collisions are too likely — better to leave it empty than to merge wrongly.
    if not normal_key(neighborhood) or area is None or price is None:
        return None
    return _group_key(
        normal_key(neighborhood),
        property_type,
        bedrooms,
        cast(Decimal, area),
        cast(Decimal, price),
    )


def _group_key(
    neighborhood: str,
    property_type: str | None,
    bedrooms: int | None,
    area: Decimal,
    price: Decimal,
) -> str:
    payload = "|".join(
        [
            neighborhood,
            property_type or "",
            str(bedrooms or 0),
            str(_bucket(area, 5)),
            str(_bucket(price, 5000)),
        ]
    )
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    return hashlib.sha1(payload.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]
