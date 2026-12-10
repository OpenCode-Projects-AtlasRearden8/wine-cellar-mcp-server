from __future__ import annotations

import json

import pytest

from wine_cellar_mcp.errors import NotFoundError, ValidationError
from wine_cellar_mcp.store import WineStore


def create_barolo(store: WineStore, **overrides):
    arguments = {
        "name": "Barolo Cascina Francia",
        "vintage": 2019,
        "producer": "Giacomo Conterno",
        "region": "Piedmont",
        "country": "Italy",
        "varietal": "Nebbiolo",
        "style": "red",
        "drink_from": "2026-01",
        "drink_until": "2032-12",
        "bottles": 2,
        "bottle_size_ml": 750,
        "location": "Basement rack A3",
        "purchase_price": 85,
        "currency": "USD",
        "notes": "Bought at release.",
        "acquired_on": "2024-05-01",
    }
    arguments.update(overrides)
    return store.create_wine(**arguments)


def test_create_wine_writes_plain_json_and_initial_event(store: WineStore):
    wine = create_barolo(store)
    assert wine["id"].startswith("w-")
    assert wine["bottle_count"] == 2
    assert wine["purchase_price"] == 85.0
    assert wine["drink_from"] == "2026-01"
    assert len(wine["bottle_events"]) == 1
    event = wine["bottle_events"][0]
    assert event["type"] == "add"
    assert event["quantity"] == 2
    assert event["date"] == "2024-05-01"

    path = store.wines_dir / f"{wine['id']}.json"
    assert path.exists()
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored == wine


def test_create_wine_without_initial_bottles_has_no_event(store: WineStore):
    wine = create_barolo(store, bottles=0)
    assert wine["bottle_count"] == 0
    assert wine["bottle_events"] == []


def test_add_and_remove_bottles(store: WineStore):
    wine = create_barolo(store)
    wine_id = wine["id"]

    updated, event = store.add_bottles(
        wine_id=wine_id,
        quantity=4,
        note="Auction case",
        acquired_on="2026-11-20",
    )
    assert updated["bottle_count"] == 6
    assert event["type"] == "add"
    assert event["date"] == "2026-11-20"
    assert len(updated["bottle_events"]) == 2

    updated, removed = store.remove_bottles(
        wine_id=wine_id, quantity=2, reason="Gift", removed_on="2026-11-01"
    )
    assert updated["bottle_count"] == 4
    assert removed["type"] == "remove"
    assert removed["note"] == "Gift"
    assert removed["date"] == "2026-11-01"

    with pytest.raises(ValidationError, match="cannot remove 9 bottles"):
        store.remove_bottles(wine_id=wine_id, quantity=9)
    assert store.get(wine_id)["bottle_count"] == 4

    with pytest.raises(ValidationError, match="cannot exceed 10000"):
        store.add_bottles(wine_id=wine_id, quantity=9999)
    assert store.get(wine_id)["bottle_count"] == 4


def test_set_drink_window_and_clear_one_side(store: WineStore):
    wine = create_barolo(store)
    wine_id = wine["id"]

    updated = store.set_drink_window(wine_id=wine_id, drink_from="2027-03", drink_until="2035-06")
    assert updated["drink_from"] == "2027-03"
    assert updated["drink_until"] == "2035-06"

    cleared = store.set_drink_window(wine_id=wine_id, drink_from="", drink_until="2035-06")
    assert cleared["drink_from"] is None
    assert cleared["drink_until"] == "2035-06"

    with pytest.raises(ValidationError):
        store.set_drink_window(wine_id=wine_id, drink_from="2036-01", drink_until="2035-06")


def test_log_tasting_with_and_without_consuming(store: WineStore):
    wine = create_barolo(store)
    wine_id = wine["id"]

    updated, tasting = store.log_tasting(
        wine_id=wine_id,
        tasted_on="2026-12-01",
        rating=5,
        notes="Tar, roses, still tight after two hours.",
    )
    assert updated["bottle_count"] == 2
    assert tasting["rating"] == 5
    assert len(updated["tastings"]) == 1
    assert updated["bottle_events"][-1]["type"] == "add"

    updated, consumed = store.log_tasting(
        wine_id=wine_id,
        tasted_on="2026-12-02",
        rating=4,
        notes="Better on day two.",
        consume_bottle=True,
    )
    assert updated["bottle_count"] == 1
    assert consumed["rating"] == 4
    assert updated["bottle_events"][-1]["type"] == "tasting"
    assert len(updated["tastings"]) == 2

    with pytest.raises(ValidationError):
        store.log_tasting(wine_id=wine_id, tasted_on="2026-12-03", rating=9)

    store.remove_bottles(wine_id=wine_id, quantity=1)
    with pytest.raises(ValidationError, match="has none left"):
        store.log_tasting(wine_id=wine_id, tasted_on="2026-12-03", consume_bottle=True)
    assert store.get(wine_id)["bottle_count"] == 0


def test_list_search_and_lookup_errors(store: WineStore):
    first = create_barolo(store)
    second = create_barolo(
        store,
        name="Chablis Les Clos",
        vintage="NV",
        producer="William Fevre",
        region="Burgundy",
        varietal="Chardonnay",
        style="white",
    )

    assert [wine["id"] for wine in store.list()] == [first["id"], second["id"]]
    assert [wine["id"] for wine in store.list(search="nebbiolo")] == [first["id"]]
    assert [wine["id"] for wine in store.list(search="fevre")] == [second["id"]]
    assert store.list(search="riesling") == []

    with pytest.raises(NotFoundError):
        store.get("w-0000000000")
    with pytest.raises(ValidationError):
        store.get("b-0000000000")


def test_malformed_wine_file_is_reported(store: WineStore):
    create_barolo(store)
    path = next(store.wines_dir.glob("w-*.json"))
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValidationError, match="could not read wine"):
        store.get(path.stem)


def test_export_json_writes_backup(store: WineStore, tmp_path):
    first = create_barolo(store)
    create_barolo(store, name="Chablis", vintage=2021, style="white", bottles=3, purchase_price=40)

    destination = tmp_path / "backup.json"
    result = store.export_json(str(destination))
    assert result["output_path"] == str(destination.resolve())
    assert result["wine_count"] == 2
    assert result["total_bottles"] == 5

    payload = json.loads(destination.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["wine_count"] == 2
    assert payload["total_bottles"] == 5
    assert payload["wines"][0]["id"] == first["id"]
    assert payload["wines"][0]["name"] == "Barolo Cascina Francia"
    assert payload["wines"][1]["name"] == "Chablis"

    default = store.export_json()
    assert default["wine_count"] == 2
    assert default["output_path"].startswith(str(store.exports_dir))


def test_create_wine_rejects_bad_input_without_writing(store: WineStore):
    with pytest.raises(ValidationError):
        create_barolo(store, style="beer")
    with pytest.raises(ValidationError):
        create_barolo(store, drink_from="2033-01", drink_until="2032-12")
    with pytest.raises(ValidationError):
        create_barolo(store, vintage=1500)
    assert store.list() == []


def test_import_csv_preview_and_real_import(store: WineStore, tmp_path):
    csv_path = tmp_path / "cellar.csv"
    csv_path.write_text(
        "\ufeffWine Name,Year,Winery,Grape,Type,Drink From,Drink Until,Bottle Count,"
        "Bottle Size,Price,Currency,Storage,Notes,Extra\n"
        "Barolo,2019,Giacomo Conterno,Nebbiolo,red,2026-01,2032-12,2,750,85,USD,"
        "Rack A3,\"Tar, roses\",ignore me\n"
        "Chablis,NV,William Fevre,Chardonnay,white,2030-01,2040-12,3,750,40,EUR,"
        "Rack B1,,\n",
        encoding="utf-8",
    )

    preview = store.import_csv(str(csv_path), dry_run=True)
    assert preview["ok"] is True
    assert preview["dry_run"] is True
    assert preview["candidate_count"] == 2
    assert preview["imported_count"] == 0
    assert preview["ignored_columns"] == ["Extra"]
    assert [wine["row"] for wine in preview["wines"]] == [2, 3]
    assert store.list() == []

    report = store.import_csv(str(csv_path))
    assert report["ok"] is True
    assert report["imported_count"] == 2
    assert report["errors"] == []
    assert report["ignored_columns"] == ["Extra"]
    assert len(report["wines"]) == 2
    assert len(list(store.wines_dir.glob("w-*.json"))) == 2

    wines = {wine["name"]: wine for wine in store.list()}
    assert wines["Barolo"]["vintage"] == 2019
    assert wines["Barolo"]["bottle_count"] == 2
    assert wines["Barolo"]["notes"] == "Tar, roses"
    assert wines["Barolo"]["drink_until"] == "2032-12"
    assert wines["Chablis"]["vintage"] == "NV"
    assert wines["Chablis"]["style"] == "white"
    assert wines["Chablis"]["bottle_count"] == 3
    assert wines["Chablis"]["purchase_price"] == 40.0


def test_import_csv_rejects_any_invalid_row_without_writing(store: WineStore, tmp_path):
    csv_path = tmp_path / "bad.csv"
    csv_path.write_text(
        "name,vintage,producer,bottles\n"
        "Good Wine,2020,Good Producer,1\n"
        "Bad Wine,1500,Bad Producer,2\n",
        encoding="utf-8",
    )
    report = store.import_csv(str(csv_path))
    assert report["ok"] is False
    assert report["imported_count"] == 0
    assert len(report["errors"]) == 1
    assert report["errors"][0]["row"] == 3
    assert "vintage" in report["errors"][0]["error"]
    assert store.list() == []


def test_import_csv_header_errors_and_empty_file(store: WineStore, tmp_path):
    missing = tmp_path / "missing.csv"
    missing.write_text("name,producer\nBarolo,Conterno\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="vintage"):
        store.import_csv(str(missing))

    duplicate = tmp_path / "duplicate.csv"
    duplicate.write_text("name,vintage,quantity,bottle count\nA,2020,1,1\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="two columns"):
        store.import_csv(str(duplicate))

    empty = tmp_path / "empty.csv"
    empty.write_text("name,vintage\n,\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="no wine rows"):
        store.import_csv(str(empty))

    with pytest.raises(ValidationError, match="not found"):
        store.import_csv(str(tmp_path / "nope.csv"))


def test_import_csv_accepts_semicolon_delimited_exports(store: WineStore, tmp_path):
    csv_path = tmp_path / "semicolon.csv"
    csv_path.write_text(
        "name;vintage;producer;bottles\nBarolo;2019;Giacomo Conterno;1\n",
        encoding="utf-8",
    )
    report = store.import_csv(str(csv_path))
    assert report["ok"] is True
    assert report["imported_count"] == 1
    assert store.list()[0]["name"] == "Barolo"
