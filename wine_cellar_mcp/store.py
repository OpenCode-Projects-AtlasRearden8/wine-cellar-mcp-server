"""Plain-file JSON storage for a local wine cellar."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .cellar import (
    SCHEMA_VERSION,
    WINE_ID_RE,
    clean_text,
    local_today,
    new_id,
    parse_iso_date,
    parse_month,
    searchable_text,
    sort_wines,
    utc_now,
    validate_bool,
    validate_bottle_count,
    validate_bottle_size,
    validate_currency,
    validate_price,
    validate_quantity,
    validate_rating,
    validate_style,
    validate_vintage,
    validate_window,
)
from .csv_import import read_wine_csv
from .errors import NotFoundError, ValidationError


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(temporary, path)


class WineStore:
    """Read and write one JSON file per wine vintage beneath a local directory."""

    def __init__(self, data_dir: Any) -> None:
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.wines_dir = self.data_dir / "wines"
        self.exports_dir = self.data_dir / "exports"
        self.wines_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)

    def _wine_path(self, wine_id: str) -> Path:
        if not isinstance(wine_id, str) or not WINE_ID_RE.match(wine_id):
            raise ValidationError("wine_id must look like w- followed by 10 lowercase hex characters")
        return self.wines_dir / f"{wine_id}.json"

    def save(self, wine: Dict[str, Any]) -> None:
        _write_json(self._wine_path(wine["id"]), wine)

    def _new_wine_id(self) -> str:
        for _ in range(20):
            candidate = new_id("w")
            if not self._wine_path(candidate).exists():
                return candidate
        raise ValidationError("could not allocate a unique wine id; try again")

    def create_wine(
        self,
        *,
        name: Any,
        vintage: Any,
        producer: Any = "",
        region: Any = "",
        country: Any = "",
        varietal: Any = "",
        style: Any = "red",
        drink_from: Any = None,
        drink_until: Any = None,
        bottles: Any = 0,
        bottle_size_ml: Any = 750,
        location: Any = "",
        purchase_price: Any = None,
        currency: Any = "USD",
        notes: Any = "",
        acquired_on: Any = None,
    ) -> Dict[str, Any]:
        now = utc_now()
        from_month = parse_month(drink_from, "drink_from")
        until_month = parse_month(drink_until, "drink_until")
        validate_window(from_month, until_month)
        bottle_count = validate_bottle_count(bottles)
        wine_id = self._new_wine_id()

        wine: Dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "id": wine_id,
            "name": clean_text(name, "name", required=True, max_length=160),
            "producer": clean_text(producer, "producer", max_length=160),
            "vintage": validate_vintage(vintage),
            "style": validate_style(style),
            "varietal": clean_text(varietal, "varietal", max_length=160),
            "region": clean_text(region, "region", max_length=160),
            "country": clean_text(country, "country", max_length=120),
            "drink_from": from_month,
            "drink_until": until_month,
            "bottle_count": bottle_count,
            "bottle_size_ml": validate_bottle_size(bottle_size_ml),
            "location": clean_text(location, "location", max_length=200),
            "purchase_price": validate_price(purchase_price),
            "currency": validate_currency(currency),
            "notes": clean_text(notes, "notes"),
            "created_at": now,
            "updated_at": now,
            "bottle_events": [],
            "tastings": [],
        }

        if bottle_count:
            event_date = parse_iso_date(acquired_on, "acquired_on", default=local_today())
            wine["bottle_events"].append(
                {
                    "id": new_id("e"),
                    "type": "add",
                    "quantity": bottle_count,
                    "date": event_date.isoformat(),
                    "note": "Initial cellar entry",
                    "created_at": now,
                }
            )

        self.save(wine)
        return copy.deepcopy(wine)

    def get(self, wine_id: str) -> Dict[str, Any]:
        path = self._wine_path(wine_id)
        if not path.exists():
            raise NotFoundError(f"no wine found with id {wine_id}")
        try:
            with path.open("r", encoding="utf-8") as handle:
                wine = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError(f"could not read wine {wine_id}: {exc}") from exc
        if not isinstance(wine, dict) or wine.get("id") != wine_id:
            raise ValidationError(f"wine file for {wine_id} is malformed")
        if wine.get("schema_version") != SCHEMA_VERSION:
            raise ValidationError(f"wine file for {wine_id} uses an unsupported schema version")
        for key in ("bottle_events", "tastings"):
            if not isinstance(wine.get(key), list):
                raise ValidationError(f"wine file for {wine_id} is missing its {key} list")
        return wine

    def _update(self, wine_id: str, mutation: Any) -> Dict[str, Any]:
        wine = self.get(wine_id)
        mutation(wine)
        wine["updated_at"] = utc_now()
        self.save(wine)
        return copy.deepcopy(wine)

    def list(self, search: Optional[str] = None) -> List[Dict[str, Any]]:
        wines: List[Dict[str, Any]] = []
        query = clean_text(search, "search", max_length=200).casefold() if search else ""
        for path in sorted(self.wines_dir.glob("w-*.json")):
            try:
                with path.open("r", encoding="utf-8") as handle:
                    wine = json.load(handle)
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(wine, dict) or not isinstance(wine.get("id"), str):
                continue
            if not isinstance(wine.get("bottle_events"), list) or not isinstance(wine.get("tastings"), list):
                continue
            if query and query not in searchable_text(wine):
                continue
            wines.append(wine)
        return copy.deepcopy(sort_wines(wines))

    def add_bottles(
        self,
        *,
        wine_id: str,
        quantity: Any,
        note: Any = "",
        acquired_on: Any = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        amount = validate_quantity(quantity)
        event = {
            "id": new_id("e"),
            "type": "add",
            "quantity": amount,
            "date": parse_iso_date(acquired_on, "acquired_on", default=local_today()).isoformat(),
            "note": clean_text(note, "note", max_length=400),
            "created_at": utc_now(),
        }

        def mutation(wine: Dict[str, Any]) -> None:
            total = int(wine.get("bottle_count", 0)) + amount
            if total > 10000:
                raise ValidationError("bottle_count cannot exceed 10000")
            wine["bottle_count"] = total
            wine["bottle_events"].append(event)

        wine = self._update(wine_id, mutation)
        return wine, copy.deepcopy(event)

    def remove_bottles(
        self,
        *,
        wine_id: str,
        quantity: Any,
        reason: Any = "",
        removed_on: Any = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        amount = validate_quantity(quantity)
        reason_text = clean_text(reason, "reason", max_length=400)
        event = {
            "id": new_id("e"),
            "type": "remove",
            "quantity": amount,
            "date": parse_iso_date(removed_on, "removed_on", default=local_today()).isoformat(),
            "note": reason_text,
            "created_at": utc_now(),
        }

        def mutation(wine: Dict[str, Any]) -> None:
            current = int(wine.get("bottle_count", 0))
            if amount > current:
                raise ValidationError(
                    f"cannot remove {amount} bottles; only {current} remain for {wine_id}"
                )
            wine["bottle_count"] = current - amount
            wine["bottle_events"].append(event)

        wine = self._update(wine_id, mutation)
        return wine, copy.deepcopy(event)

    def set_drink_window(
        self,
        *,
        wine_id: str,
        drink_from: Any,
        drink_until: Any,
    ) -> Dict[str, Any]:
        from_month = parse_month(drink_from, "drink_from")
        until_month = parse_month(drink_until, "drink_until")
        validate_window(from_month, until_month)

        def mutation(wine: Dict[str, Any]) -> None:
            wine["drink_from"] = from_month
            wine["drink_until"] = until_month

        return self._update(wine_id, mutation)

    def log_tasting(
        self,
        *,
        wine_id: str,
        tasted_on: Any,
        rating: Any = None,
        notes: Any = "",
        consume_bottle: Any = False,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        tasting_date = parse_iso_date(tasted_on, "tasted_on")
        score = validate_rating(rating)
        consume = validate_bool(consume_bottle, "consume_bottle")
        now = utc_now()
        tasting = {
            "id": new_id("t"),
            "date": tasting_date.isoformat(),
            "rating": score,
            "notes": clean_text(notes, "notes"),
            "created_at": now,
        }
        event = {
            "id": new_id("e"),
            "type": "tasting",
            "quantity": 1,
            "date": tasting_date.isoformat(),
            "note": "Bottle consumed with tasting",
            "created_at": now,
        }

        def mutation(wine: Dict[str, Any]) -> None:
            if consume:
                current = int(wine.get("bottle_count", 0))
                if current <= 0:
                    raise ValidationError(f"cannot consume a bottle; {wine_id} has none left")
                wine["bottle_count"] = current - 1
                wine["bottle_events"].append(event)
            wine["tastings"].append(tasting)

        wine = self._update(wine_id, mutation)
        return wine, copy.deepcopy(tasting)

    def _create_import_rows(self, rows: List[Tuple[int, Dict[str, Any]]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        created: List[Dict[str, Any]] = []
        errors: List[Dict[str, Any]] = []
        for row_number, arguments in rows:
            try:
                created.append(self.create_wine(**arguments))
            except ValidationError as exc:
                errors.append({"row": row_number, "error": str(exc)})
            except OSError as exc:
                errors.append({"row": row_number, "error": "could not write wine: {0}".format(exc)})
        return created, errors

    def import_csv(self, csv_path: Any, dry_run: Any = False) -> Dict[str, Any]:
        """Import wine rows from a local CSV spreadsheet export.

        Validation happens in a temporary store first, so a row error never leaves
        a partial import behind. Set dry_run to preview without touching the cellar.
        """

        path_text = clean_text(csv_path, "csv_path", required=True, max_length=1000)
        path = Path(path_text).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        path = path.resolve()
        if not path.exists():
            raise ValidationError("CSV file not found: {0}".format(path))
        if not path.is_file():
            raise ValidationError("CSV path is not a file: {0}".format(path))
        preview_only = validate_bool(dry_run, "dry_run")

        rows, row_errors, skipped_blank, ignored_columns = read_wine_csv(path)
        if not rows and not row_errors:
            raise ValidationError("CSV contains no wine rows")

        with tempfile.TemporaryDirectory(prefix="wine-cellar-import-") as temporary:
            probe = WineStore(temporary)
            _, validation_errors = probe._create_import_rows(rows)

        errors = sorted(row_errors + validation_errors, key=lambda item: item["row"])
        report: Dict[str, Any] = {
            "csv_path": str(path),
            "dry_run": preview_only,
            "ok": not errors,
            "rows_found": len(rows) + len(row_errors),
            "candidate_count": len(rows),
            "imported_count": 0,
            "skipped_blank_rows": skipped_blank,
            "ignored_columns": ignored_columns,
            "errors": errors,
            "wines": [],
        }
        if errors:
            return report

        if preview_only:
            report["wines"] = [
                {
                    "row": row_number,
                    "name": arguments.get("name", ""),
                    "vintage": arguments.get("vintage", ""),
                }
                for row_number, arguments in rows
            ]
            return report

        created, write_errors = self._create_import_rows(rows)
        if write_errors:
            for wine in created:
                try:
                    self._wine_path(wine["id"]).unlink()
                except OSError:
                    pass
            report["ok"] = False
            report["errors"] = sorted(write_errors, key=lambda item: item["row"])
            return report

        report["imported_count"] = len(created)
        report["wines"] = [
            {"id": wine["id"], "name": wine["name"], "vintage": wine["vintage"]}
            for wine in created
        ]
        return report

    def export_json(self, output_path: Any = None) -> Dict[str, Any]:
        wines = self.list()
        payload = {
            "schema_version": SCHEMA_VERSION,
            "exported_at": utc_now(),
            "wine_count": len(wines),
            "total_bottles": sum(int(wine.get("bottle_count", 0)) for wine in wines),
            "wines": wines,
        }
        if output_path is None or (isinstance(output_path, str) and not output_path.strip()):
            stamp = utc_now().replace("-", "").replace(":", "")
            destination = self.exports_dir / f"cellar-export-{stamp}.json"
        else:
            destination = Path(clean_text(output_path, "output_path", required=True, max_length=1000))
            if not destination.is_absolute():
                destination = Path.cwd() / destination
            destination = destination.expanduser().resolve()
        _write_json(destination, payload)
        return {
            "output_path": str(destination),
            "wine_count": payload["wine_count"],
            "total_bottles": payload["total_bottles"],
        }
