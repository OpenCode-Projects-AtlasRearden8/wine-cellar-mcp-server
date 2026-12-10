from __future__ import annotations

import json
from pathlib import Path

import pytest

jsonschema = pytest.importorskip("jsonschema")

from wine_cellar_mcp.server import TOOLS  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schema" / "wine.schema.json"


@pytest.fixture(scope="module")
def validator():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


def test_schema_file_is_valid_json_schema():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    jsonschema.Draft202012Validator.check_schema(schema)


def test_created_wines_match_schema(store, validator):
    wine = store.create_wine(
        name="Barolo Cascina Francia",
        vintage=2019,
        producer="Giacomo Conterno",
        region="Piedmont",
        country="Italy",
        varietal="Nebbiolo",
        style="red",
        drink_from="2026-01",
        drink_until="2032-12",
        bottles=2,
        bottle_size_ml=750,
        location="Basement rack A3",
        purchase_price=85,
        currency="USD",
        notes="Bought at release.",
        acquired_on="2024-05-01",
    )
    store.add_bottles(wine_id=wine["id"], quantity=3, note="Auction case", acquired_on="2026-11-20")
    store.log_tasting(
        wine_id=wine["id"],
        tasted_on="2026-12-01",
        rating=5,
        notes="Tar, roses, long finish.",
        consume_bottle=True,
    )
    final = store.get(wine["id"])
    errors = sorted(validator.iter_errors(final), key=lambda error: error.path)
    assert errors == [], [error.message for error in errors]

    zero = store.create_wine(name="Library Wine", vintage="NV", bottles=0)
    errors = sorted(validator.iter_errors(zero), key=lambda error: error.path)
    assert errors == [], [error.message for error in errors]


def test_exported_wines_match_schema(store, validator, tmp_path):
    store.create_wine(name="Chablis", vintage=2021, style="white", bottles=3)
    destination = tmp_path / "backup.json"
    store.export_json(str(destination))
    payload = json.loads(destination.read_text(encoding="utf-8"))
    for wine in payload["wines"]:
        errors = sorted(validator.iter_errors(wine), key=lambda error: error.path)
        assert errors == [], [error.message for error in errors]


def test_schema_rejects_unknown_fields(validator, store):
    wine = store.create_wine(name="Barolo", vintage=2019, bottles=1)
    wine["surprise"] = True
    assert list(validator.iter_errors(wine))


def test_tool_input_schemas_are_valid_and_internally_consistent():
    names = [tool["name"] for tool in TOOLS]
    assert len(names) == len(set(names))
    for tool in TOOLS:
        schema = tool["inputSchema"]
        jsonschema.Draft202012Validator.check_schema(schema)
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) <= set(schema["properties"])
        assert tool["description"].strip()
