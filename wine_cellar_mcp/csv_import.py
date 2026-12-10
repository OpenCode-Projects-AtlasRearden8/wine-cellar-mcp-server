"""Read spreadsheet exports as CSV rows for the wine cellar importer."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .errors import ValidationError

MAX_IMPORT_ROWS = 10000

CANONICAL_FIELDS = (
    "name",
    "vintage",
    "producer",
    "region",
    "country",
    "varietal",
    "style",
    "drink_from",
    "drink_until",
    "bottles",
    "bottle_size_ml",
    "location",
    "purchase_price",
    "currency",
    "notes",
    "acquired_on",
)

HEADER_ALIASES: Dict[str, Tuple[str, ...]] = {
    "name": ("wine", "wine name", "title"),
    "vintage": ("year", "harvest", "harvest year"),
    "producer": ("winery", "maker", "estate", "domaine"),
    "region": ("appellation", "area", "subregion"),
    "country": ("nation",),
    "varietal": ("variety", "grape", "grapes", "blend"),
    "style": ("type", "wine type", "color", "colour"),
    "drink_from": ("drink start", "window start", "start", "from"),
    "drink_until": ("drink end", "window end", "end", "until"),
    "bottles": ("bottle count", "count", "qty", "quantity", "on hand", "in stock"),
    "bottle_size_ml": ("bottle size", "size", "ml"),
    "location": ("storage", "rack", "bin", "cellar location"),
    "purchase_price": ("price", "cost", "unit price", "bottle price"),
    "currency": ("ccy",),
    "notes": ("note", "comments", "comment", "description"),
    "acquired_on": ("acquired", "bought on", "purchase date", "date acquired"),
}


def normalize_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).strip().casefold()).strip()


def _build_lookup() -> Dict[str, str]:
    lookup: Dict[str, str] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for alias in (canonical, *aliases):
            lookup[normalize_header(alias)] = canonical
    return lookup


HEADER_LOOKUP = _build_lookup()


def map_headers(fieldnames: List[str]) -> Tuple[Dict[str, str], List[str]]:
    """Map CSV headers to canonical fields and return ignored header names."""

    mapping: Dict[str, str] = {}
    sources: Dict[str, str] = {}
    ignored: List[str] = []
    for header in fieldnames:
        canonical = HEADER_LOOKUP.get(normalize_header(header))
        if canonical is None:
            ignored.append(str(header))
            continue
        if canonical in mapping:
            raise ValidationError(
                "CSV has two columns for {0}: '{1}' and '{2}'".format(
                    canonical, sources[canonical], header
                )
            )
        mapping[canonical] = header
        sources[canonical] = str(header)

    for required in ("name", "vintage"):
        if required not in mapping:
            raise ValidationError(
                "CSV needs a '{0}' column. Use headers such as name, vintage, producer, "
                "drink_from, drink_until, bottles, and location.".format(required)
            )
    return mapping, ignored


def read_wine_csv(path: Path) -> Tuple[List[Tuple[int, Dict[str, str]]], List[Dict[str, Any]], int, List[str]]:
    """Read a CSV file into row arguments, row errors, skipped blanks, and ignored headers."""

    try:
        handle = path.open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise ValidationError("could not open CSV file {0}: {1}".format(path, exc)) from exc

    rows: List[Tuple[int, Dict[str, str]]] = []
    errors: List[Dict[str, Any]] = []
    skipped = 0
    try:
        with handle:
            sample = handle.read(4096)
            handle.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            reader = csv.DictReader(handle, dialect=dialect)
            if not reader.fieldnames:
                raise ValidationError("CSV file must start with a header row")
            mapping, ignored = map_headers(reader.fieldnames)

            for row_number, row in enumerate(reader, start=2):
                if len(rows) + len(errors) >= MAX_IMPORT_ROWS:
                    raise ValidationError(
                        "CSV has more than {0} data rows; split the file before importing".format(
                            MAX_IMPORT_ROWS
                        )
                    )
                if None in row:
                    errors.append(
                        {"row": row_number, "error": "row has more values than the header row"}
                    )
                    continue
                arguments: Dict[str, str] = {}
                for canonical, header in mapping.items():
                    value = row.get(header)
                    text = "" if value is None else str(value).strip()
                    if not text and canonical not in ("name", "vintage"):
                        continue
                    arguments[canonical] = text
                if not any(arguments.values()):
                    skipped += 1
                    continue
                rows.append((row_number, arguments))
    except UnicodeDecodeError as exc:
        raise ValidationError("CSV file is not valid UTF-8: {0}".format(exc)) from exc
    except csv.Error as exc:
        raise ValidationError("could not parse CSV file {0}: {1}".format(path, exc)) from exc

    return rows, errors, skipped, ignored
