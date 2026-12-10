from __future__ import annotations

from datetime import date

import pytest

from wine_cellar_mcp.cellar import (
    analyze_wine,
    cellar_summary,
    clean_text,
    parse_iso_date,
    parse_month,
    searchable_text,
    sort_wines,
    summarize_wine,
    validate_bool,
    validate_bottle_count,
    validate_currency,
    validate_price,
    validate_quantity,
    validate_rating,
    validate_style,
    validate_vintage,
    validate_window,
)
from wine_cellar_mcp.errors import ValidationError


def make_wine(**overrides):
    wine = {
        "id": "w-0123456789",
        "name": "Barolo",
        "producer": "Giacomo Conterno",
        "vintage": 2019,
        "style": "red",
        "varietal": "Nebbiolo",
        "region": "Piedmont",
        "country": "Italy",
        "drink_from": "2026-01",
        "drink_until": "2032-12",
        "bottle_count": 3,
        "bottle_size_ml": 750,
        "location": "Rack A3",
        "purchase_price": 85.0,
        "currency": "USD",
        "notes": "",
        "tastings": [],
    }
    wine.update(overrides)
    return wine


def test_clean_text_trims_and_rejects_bad_types():
    assert clean_text("  Barolo  ", "name", required=True) == "Barolo"
    assert clean_text(None, "notes") == ""
    assert clean_text(2019, "name") == "2019"
    with pytest.raises(ValidationError):
        clean_text("", "name", required=True)
    with pytest.raises(ValidationError):
        clean_text(True, "name")
    with pytest.raises(ValidationError):
        clean_text("too long", "name", max_length=3)


def test_vintage_normalization():
    assert validate_vintage(2019) == 2019
    assert validate_vintage("2019") == 2019
    assert validate_vintage(2019.0) == 2019
    assert validate_vintage("nv") == "NV"
    assert validate_vintage("NV") == "NV"
    with pytest.raises(ValidationError):
        validate_vintage(1799)
    with pytest.raises(ValidationError):
        validate_vintage(2019.5)
    with pytest.raises(ValidationError):
        validate_vintage("last year")
    with pytest.raises(ValidationError):
        validate_vintage("")


def test_month_and_date_parsing():
    assert parse_month("2028-10", "drink_from") == "2028-10"
    assert parse_month("2028-10-17", "drink_from") == "2028-10"
    assert parse_month("", "drink_from") is None
    assert parse_month(None, "drink_from") is None
    with pytest.raises(ValidationError):
        parse_month("2028-13", "drink_from")
    with pytest.raises(ValidationError):
        parse_month("2028-02-31", "drink_from")
    with pytest.raises(ValidationError):
        parse_month("October 2028", "drink_from")

    assert parse_iso_date("2026-12-10", "tasted_on") == date(2026, 12, 10)
    assert parse_iso_date("", "tasted_on", default=date(2026, 1, 2)) == date(2026, 1, 2)
    with pytest.raises(ValidationError):
        parse_iso_date("2026-02-30", "tasted_on")
    with pytest.raises(ValidationError):
        parse_iso_date("", "tasted_on")


def test_window_validation_and_empty_side():
    validate_window("2026-01", "2032-12")
    validate_window(None, "2032-12")
    validate_window("2026-01", None)
    with pytest.raises(ValidationError):
        validate_window("2033-01", "2032-12")


def test_style_currency_price_and_rating_validation():
    assert validate_style("Red") == "red"
    assert validate_style("rosé") == "rose"
    with pytest.raises(ValidationError):
        validate_style("beer")

    assert validate_currency("usd") == "USD"
    assert validate_currency("") == "USD"
    with pytest.raises(ValidationError):
        validate_currency("US")

    assert validate_price("19.999") == 20.0
    assert validate_price(None) is None
    with pytest.raises(ValidationError):
        validate_price(-1)

    assert validate_rating(4) == 4
    assert validate_rating("5") == 5
    assert validate_rating(None) is None
    with pytest.raises(ValidationError):
        validate_rating(6)


def test_counts_and_boolean_validation():
    assert validate_bottle_count(0) == 0
    assert validate_bottle_count("12") == 12
    with pytest.raises(ValidationError):
        validate_bottle_count(-1)
    assert validate_quantity(2) == 2
    with pytest.raises(ValidationError):
        validate_quantity(0)
    assert validate_bool("yes") is True
    assert validate_bool("false") is False
    with pytest.raises(ValidationError):
        validate_bool("maybe")


def test_analyze_ready_not_yet_past_no_window_and_empty():
    as_of = date(2026, 12, 10)

    ready = analyze_wine(make_wine(), as_of)
    assert ready["status"] == "ready"
    assert ready["ready"] is True
    assert ready["status_label"] == "Ready to drink"
    assert ready["months_until_ready"] is None
    assert ready["months_past_window"] is None

    not_yet = analyze_wine(make_wine(drink_from="2027-03"), as_of)
    assert not_yet["status"] == "not_yet"
    assert not_yet["ready"] is False
    assert not_yet["months_until_ready"] == 3

    past = analyze_wine(make_wine(drink_until="2026-09"), as_of)
    assert past["status"] == "past_window"
    assert past["months_past_window"] == 3

    unplanned = analyze_wine(make_wine(drink_from=None, drink_until=None), as_of)
    assert unplanned["status"] == "no_window"
    assert unplanned["ready"] is False

    empty = analyze_wine(make_wine(bottle_count=0), as_of)
    assert empty["status"] == "empty"

    open_start = analyze_wine(make_wine(drink_from=None, drink_until="2030-01"), as_of)
    assert open_start["status"] == "ready"
    open_end = analyze_wine(make_wine(drink_from="2020-01", drink_until=None), as_of)
    assert open_end["status"] == "ready"


def test_analysis_includes_rating_statistics():
    wine = make_wine(
        tastings=[
            {"id": "t-1111111111", "date": "2026-11-01", "rating": 4, "notes": "", "created_at": "2026-11-01T00:00:00Z"},
            {"id": "t-2222222222", "date": "2026-12-01", "rating": 5, "notes": "", "created_at": "2026-12-01T00:00:00Z"},
            {"id": "t-3333333333", "date": "2026-10-01", "rating": None, "notes": "", "created_at": "2026-10-01T00:00:00Z"},
        ]
    )
    analysis = analyze_wine(wine, date(2026, 12, 10))
    assert analysis["tasting_count"] == 3
    assert analysis["average_rating"] == 4.5
    assert analysis["last_tasted_on"] == "2026-12-01"

    summary = summarize_wine(wine, date(2026, 12, 10))
    assert summary["name"] == "Barolo"
    assert summary["ready"] is True
    assert summary["bottle_count"] == 3


def test_cellar_summary_counts_bottles_statuses_and_value():
    wines = [
        make_wine(id="w-0000000001", name="A", bottle_count=3, purchase_price=20.0, currency="USD"),
        make_wine(id="w-0000000002", name="B", bottle_count=2, purchase_price=10.0, currency="EUR"),
        make_wine(id="w-0000000003", name="C", bottle_count=4, drink_from="2027-03", purchase_price=None),
        make_wine(id="w-0000000004", name="D", bottle_count=1, drink_until="2026-09", purchase_price=5.0),
        make_wine(id="w-0000000005", name="E", bottle_count=0, purchase_price=30.0),
        make_wine(id="w-0000000006", name="F", bottle_count=2, drink_from=None, drink_until=None, purchase_price=None),
    ]
    summary = cellar_summary(wines, date(2026, 12, 10))
    assert summary["wine_count"] == 6
    assert summary["total_bottles"] == 12
    assert summary["ready_wines"] == 2
    assert summary["ready_bottles"] == 5
    assert summary["not_yet_wines"] == 1
    assert summary["past_window_wines"] == 1
    assert summary["no_window_wines"] == 1
    assert summary["empty_wines"] == 1
    assert summary["value_by_currency"] == {"EUR": 20.0, "USD": 65.0}
    assert summary["by_style"]["red"] == 6


def test_sorting_and_search_text():
    wines = [
        make_wine(id="w-0000000002", name="Zinfandel", vintage="NV"),
        make_wine(id="w-0000000001", name="Barolo", vintage=2020),
        make_wine(id="w-0000000003", name="Barolo", vintage=2019),
    ]
    ordered = sort_wines(wines)
    assert [wine["id"] for wine in ordered] == [
        "w-0000000003",
        "w-0000000001",
        "w-0000000002",
    ]
    haystack = searchable_text(make_wine())
    assert "giacomo conterno" in haystack
    assert "nebbiolo" in haystack
