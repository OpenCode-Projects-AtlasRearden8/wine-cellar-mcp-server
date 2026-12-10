"""Validation, date handling, and drink-window analysis for the cellar."""

from __future__ import annotations

import math
import re
import secrets
from collections import Counter, defaultdict
from datetime import date as Date
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from .errors import ValidationError

SCHEMA_VERSION = 1
WINE_ID_RE = re.compile(r"^w-[0-9a-f]{10}$")
EVENT_ID_RE = re.compile(r"^e-[0-9a-f]{10}$")
TASTING_ID_RE = re.compile(r"^t-[0-9a-f]{10}$")
MONTH_RE = re.compile(r"^(\d{4})-(\d{2})(?:-(\d{2}))?$")
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")

STYLES = (
    "red",
    "white",
    "rose",
    "sparkling",
    "dessert",
    "fortified",
    "orange",
    "other",
)
STYLE_ALIASES = {
    "rosé": "rose",
    "rose": "rose",
    "sparkling wine": "sparkling",
    "dessert wine": "dessert",
    "fortified wine": "fortified",
    "skin contact": "orange",
}
STATUS_LABELS = {
    "ready": "Ready to drink",
    "not_yet": "Not yet ready",
    "past_window": "Past its window",
    "no_window": "No drink window set",
    "empty": "No bottles left",
}
STATUSES = ("ready", "not_yet", "past_window", "no_window", "empty")


def utc_now() -> str:
    """Return the current UTC time as a compact ISO 8601 timestamp."""

    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def local_today() -> Date:
    """Return today's date in the computer's local time zone."""

    return Date.today()


def new_id(prefix: str) -> str:
    """Create a short, URL-safe identifier such as ``w-1a2b3c4d5e``."""

    return f"{prefix}-{secrets.token_hex(5)}"


def clean_text(
    value: Any,
    field: str,
    *,
    required: bool = False,
    max_length: int = 4000,
) -> str:
    """Trim text, accept harmless scalar values, and enforce a length limit."""

    if value is None:
        value = ""
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be text, not true or false")
    if isinstance(value, (int, float)):
        value = str(value)
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text")
    text = value.strip()
    if required and not text:
        raise ValidationError(f"{field} is required")
    if len(text) > max_length:
        raise ValidationError(f"{field} must be at most {max_length} characters")
    return text


def validate_vintage(value: Any) -> Any:
    """Normalize a vintage to an integer year or ``"NV"`` for non-vintage."""

    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError("vintage is required; use a year like 2019 or NV")
    if isinstance(value, bool):
        raise ValidationError("vintage must be a year like 2019 or NV")
    if isinstance(value, str):
        text = value.strip()
        if text.upper() == "NV":
            return "NV"
        try:
            value = int(text, 10)
        except ValueError as exc:
            raise ValidationError("vintage must be a four-digit year between 1800 and 2100, or NV") from exc
    if isinstance(value, float):
        if not value.is_integer():
            raise ValidationError("vintage must be a whole year")
        value = int(value)
    if not isinstance(value, int):
        raise ValidationError("vintage must be a four-digit year between 1800 and 2100, or NV")
    if value < 1800 or value > 2100:
        raise ValidationError("vintage must be between 1800 and 2100")
    return value


def validate_style(value: Any) -> str:
    text = clean_text(value, "style", required=True, max_length=40).lower()
    text = STYLE_ALIASES.get(text, text)
    if text not in STYLES:
        raise ValidationError("style must be one of: " + ", ".join(STYLES))
    return text


def validate_currency(value: Any) -> str:
    text = clean_text(value, "currency", max_length=3).upper()
    if not text:
        return "USD"
    if not CURRENCY_RE.match(text):
        raise ValidationError("currency must be a three-letter code such as USD, EUR, or GBP")
    return text


def _coerce_int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a whole number")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValidationError(f"{field} must be a whole number")
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        try:
            number = float(text)
        except ValueError as exc:
            raise ValidationError(f"{field} must be a whole number") from exc
        if not math.isfinite(number) or not number.is_integer():
            raise ValidationError(f"{field} must be a whole number")
        return int(number)
    raise ValidationError(f"{field} must be a whole number")


def validate_bottle_count(value: Any) -> int:
    number = _coerce_int(value, "bottles")
    if number < 0 or number > 10000:
        raise ValidationError("bottles must be between 0 and 10000")
    return number


def validate_quantity(value: Any) -> int:
    number = _coerce_int(value, "quantity")
    if number < 1 or number > 10000:
        raise ValidationError("quantity must be between 1 and 10000")
    return number


def validate_bottle_size(value: Any) -> int:
    number = _coerce_int(value, "bottle_size_ml")
    if number < 1 or number > 15000:
        raise ValidationError("bottle_size_ml must be between 1 and 15000")
    return number


def validate_rating(value: Any) -> Optional[int]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    number = _coerce_int(value, "rating")
    if number < 1 or number > 5:
        raise ValidationError("rating must be a whole number from 1 to 5")
    return number


def validate_price(value: Any) -> Optional[float]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValidationError("purchase_price must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError("purchase_price must be a number") from exc
    if not math.isfinite(number) or number < 0:
        raise ValidationError("purchase_price must be zero or a positive number")
    return round(number, 2)


def validate_bool(value: Any, field: str = "flag") -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"true", "yes", "1", "on"}:
            return True
        if text in {"false", "no", "0", "off", ""}:
            return False
    raise ValidationError(f"{field} must be true or false")


def parse_iso_date(value: Any, field: str, *, default: Optional[Date] = None) -> Date:
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is None:
            raise ValidationError(f"{field} is required in YYYY-MM-DD format")
        return default
    if isinstance(value, Date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a date in YYYY-MM-DD format")
    text = value.strip()
    try:
        parsed = Date.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"{field} must be a real date in YYYY-MM-DD format") from exc
    if parsed.year < 1900 or parsed.year > 2200:
        raise ValidationError(f"{field} must be between 1900 and 2200")
    return parsed


def parse_month(value: Any, field: str) -> Optional[str]:
    """Normalize YYYY-MM or YYYY-MM-DD to YYYY-MM, or return None when empty."""

    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} must use YYYY-MM format")
    text = value.strip()
    match = MONTH_RE.match(text)
    if not match:
        raise ValidationError(f"{field} must use YYYY-MM format, for example 2026-10")
    year = int(match.group(1))
    month = int(match.group(2))
    day = match.group(3)
    if year < 1900 or year > 2200:
        raise ValidationError(f"{field} must be between 1900 and 2200")
    if month < 1 or month > 12:
        raise ValidationError(f"{field} must use a month from 01 to 12")
    if day is not None:
        try:
            Date(year, month, int(day))
        except ValueError as exc:
            raise ValidationError(f"{field} must be a real calendar date") from exc
    return f"{year:04d}-{month:02d}"


def validate_window(drink_from: Optional[str], drink_until: Optional[str]) -> None:
    if drink_from is not None and drink_until is not None and drink_from > drink_until:
        raise ValidationError("drink_from must be earlier than or equal to drink_until")


def resolve_as_of(value: Any = None) -> Date:
    if value is None or (isinstance(value, str) and not value.strip()):
        return local_today()
    return parse_iso_date(value, "as_of")


def _month_index(month: str) -> int:
    year, number = month.split("-")
    return int(year) * 12 + int(number) - 1


def analyze_wine(wine: Dict[str, Any], as_of: Date) -> Dict[str, Any]:
    """Describe whether a wine is ready, waiting, past its window, or empty."""

    current = as_of.strftime("%Y-%m")
    bottle_count = int(wine.get("bottle_count", 0))
    drink_from = wine.get("drink_from")
    drink_until = wine.get("drink_until")
    months_until_ready: Optional[int] = None
    months_past_window: Optional[int] = None

    if bottle_count <= 0:
        status = "empty"
    elif drink_from is None and drink_until is None:
        status = "no_window"
    elif drink_from is not None and current < drink_from:
        status = "not_yet"
        months_until_ready = _month_index(drink_from) - _month_index(current)
    elif drink_until is not None and current > drink_until:
        status = "past_window"
        months_past_window = _month_index(current) - _month_index(drink_until)
    else:
        status = "ready"

    ratings = [
        int(tasting["rating"])
        for tasting in wine.get("tastings", [])
        if tasting.get("rating") is not None
    ]
    tasting_dates = [tasting["date"] for tasting in wine.get("tastings", []) if tasting.get("date")]

    return {
        "status": status,
        "status_label": STATUS_LABELS[status],
        "ready": status == "ready",
        "months_until_ready": months_until_ready,
        "months_past_window": months_past_window,
        "tasting_count": len(wine.get("tastings", [])),
        "average_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
        "last_tasted_on": max(tasting_dates) if tasting_dates else None,
    }


def summarize_wine(wine: Dict[str, Any], as_of: Date) -> Dict[str, Any]:
    analysis = analyze_wine(wine, as_of)
    return {
        "id": wine["id"],
        "name": wine["name"],
        "producer": wine.get("producer", ""),
        "vintage": wine.get("vintage"),
        "style": wine.get("style", ""),
        "varietal": wine.get("varietal", ""),
        "region": wine.get("region", ""),
        "country": wine.get("country", ""),
        "drink_from": wine.get("drink_from"),
        "drink_until": wine.get("drink_until"),
        "bottle_count": wine.get("bottle_count", 0),
        "bottle_size_ml": wine.get("bottle_size_ml", 750),
        "location": wine.get("location", ""),
        "purchase_price": wine.get("purchase_price"),
        "currency": wine.get("currency", "USD"),
        "status": analysis["status"],
        "status_label": analysis["status_label"],
        "ready": analysis["ready"],
        "months_until_ready": analysis["months_until_ready"],
        "months_past_window": analysis["months_past_window"],
        "tasting_count": analysis["tasting_count"],
        "average_rating": analysis["average_rating"],
        "last_tasted_on": analysis["last_tasted_on"],
    }


def cellar_summary(wines: Iterable[Dict[str, Any]], as_of: Date) -> Dict[str, Any]:
    wine_list = list(wines)
    counts: Counter = Counter()
    style_counts: Counter = Counter()
    values: Dict[str, float] = defaultdict(float)
    total_bottles = 0
    ready_bottles = 0

    for wine in wine_list:
        analysis = analyze_wine(wine, as_of)
        counts[analysis["status"]] += 1
        style_counts[wine.get("style", "other")] += 1
        bottle_count = int(wine.get("bottle_count", 0))
        total_bottles += bottle_count
        if analysis["ready"]:
            ready_bottles += bottle_count
        price = wine.get("purchase_price")
        if price is not None and bottle_count:
            currency = wine.get("currency", "USD")
            values[currency] += float(price) * bottle_count

    return {
        "as_of": as_of.isoformat(),
        "wine_count": len(wine_list),
        "total_bottles": total_bottles,
        "ready_wines": counts.get("ready", 0),
        "ready_bottles": ready_bottles,
        "not_yet_wines": counts.get("not_yet", 0),
        "past_window_wines": counts.get("past_window", 0),
        "no_window_wines": counts.get("no_window", 0),
        "empty_wines": counts.get("empty", 0),
        "by_style": dict(sorted(style_counts.items())),
        "value_by_currency": {code: round(amount, 2) for code, amount in sorted(values.items())},
    }


def vintage_sort_key(vintage: Any) -> Any:
    if vintage == "NV":
        return (1, 9999)
    try:
        return (0, int(vintage))
    except (TypeError, ValueError):
        return (1, 9999)


def sort_wines(wines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        wines,
        key=lambda wine: (
            wine.get("name", "").casefold(),
            vintage_sort_key(wine.get("vintage")),
            wine.get("producer", "").casefold(),
            wine.get("id", ""),
        ),
    )


def searchable_text(wine: Dict[str, Any]) -> str:
    parts = [
        str(wine.get("name", "")),
        str(wine.get("producer", "")),
        str(wine.get("region", "")),
        str(wine.get("country", "")),
        str(wine.get("varietal", "")),
        str(wine.get("style", "")),
        str(wine.get("vintage", "")),
        str(wine.get("location", "")),
        str(wine.get("notes", "")),
    ]
    return " ".join(parts).casefold()
