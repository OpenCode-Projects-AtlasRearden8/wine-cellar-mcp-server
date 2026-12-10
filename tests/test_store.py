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

    updated, removed = store.remove_bottles(wine_id=wine_id, quantity=2, reason="Gift")
    assert updated["bottle_count"] == 4
    assert removed["type"] == "remove"
    assert removed["note"] == "Gift"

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
