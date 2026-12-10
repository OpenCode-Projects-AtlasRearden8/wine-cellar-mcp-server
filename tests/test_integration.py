from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_server(data_dir: Path, items):
    payload = "\n".join(json.dumps(item) for item in items) + "\n"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    process = subprocess.run(
        [sys.executable, "-m", "wine_cellar_mcp", "--data-dir", str(data_dir)],
        input=payload,
        text=True,
        capture_output=True,
        cwd=str(ROOT),
        env=env,
        timeout=60,
    )
    assert process.returncode == 0, process.stderr
    responses = [json.loads(line) for line in process.stdout.splitlines() if line.strip()]
    return responses, process


def initialize(request_id=1):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "integration-test", "version": "1.0"},
        },
    }


def tool(request_id, name, arguments):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }


def test_full_stdio_session_manages_a_real_cellar(tmp_path):
    data_dir = tmp_path / "cellar-data"
    export_path = tmp_path / "backup.json"

    first_responses, process = run_server(
        data_dir,
        [
            initialize(1),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            tool(
                2,
                "add_wine",
                {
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
                    "purchase_price": 85,
                    "currency": "USD",
                    "location": "Basement rack A3",
                    "acquired_on": "2024-05-01",
                },
            ),
            tool(
                3,
                "add_wine",
                {
                    "name": "Chablis Les Clos",
                    "vintage": 2021,
                    "producer": "William Fevre",
                    "style": "white",
                    "drink_from": "2030-01",
                    "drink_until": "2040-12",
                    "bottles": 3,
                    "purchase_price": 40,
                    "currency": "EUR",
                },
            ),
        ],
    )
    assert process.stderr == ""
    first_by_id = {response["id"]: response for response in first_responses}
    barolo = first_by_id[2]["result"]["structuredContent"]["wine"]
    chablis = first_by_id[3]["result"]["structuredContent"]["wine"]
    assert barolo["id"].startswith("w-")
    assert chablis["style"] == "white"

    second_responses, process = run_server(
        data_dir,
        [
            initialize(1),
            tool(
                4,
                "add_bottles",
                {
                    "wine_id": barolo["id"],
                    "quantity": 4,
                    "note": "Auction case",
                    "acquired_on": "2026-11-20",
                },
            ),
            tool(
                5,
                "log_tasting",
                {
                    "wine_id": barolo["id"],
                    "tasted_on": "2026-12-01",
                    "rating": 5,
                    "notes": "Tar, roses, still tight after two hours.",
                    "consume_bottle": True,
                },
            ),
            tool(6, "list_ready_to_drink", {"as_of": "2026-12-10"}),
            tool(7, "get_wine", {"wine_id": barolo["id"], "as_of": "2026-12-10"}),
            tool(8, "cellar_summary", {"as_of": "2026-12-10"}),
            tool(
                9,
                "list_wines",
                {"status": "ready", "search": "barolo", "as_of": "2026-12-10"},
            ),
            tool(10, "export_json", {"output_path": str(export_path)}),
        ],
    )
    assert process.stderr == ""
    by_id = {response["id"]: response for response in second_responses}
    assert sorted(by_id) == [1, 4, 5, 6, 7, 8, 9, 10]

    moved = by_id[4]["result"]["structuredContent"]
    assert moved["bottle_count"] == 6
    tasted = by_id[5]["result"]["structuredContent"]
    assert tasted["bottle_count"] == 5
    assert tasted["tasting"]["rating"] == 5

    ready = by_id[6]["result"]["structuredContent"]
    assert ready["as_of"] == "2026-12-10"
    assert ready["count"] == 1
    assert ready["total_bottles"] == 5
    assert ready["wines"][0]["id"] == barolo["id"]

    detail = by_id[7]["result"]["structuredContent"]
    assert detail["analysis"]["status"] == "ready"
    assert detail["analysis"]["average_rating"] == 5.0
    assert [event["type"] for event in detail["wine"]["bottle_events"]] == ["add", "add", "tasting"]

    summary = by_id[8]["result"]["structuredContent"]
    assert summary["wine_count"] == 2
    assert summary["total_bottles"] == 8
    assert summary["ready_wines"] == 1
    assert summary["ready_bottles"] == 5
    assert summary["not_yet_wines"] == 1
    assert summary["value_by_currency"] == {"EUR": 120.0, "USD": 425.0}

    filtered = by_id[9]["result"]["structuredContent"]
    assert filtered["count"] == 1
    assert filtered["wines"][0]["id"] == barolo["id"]

    exported = by_id[10]["result"]["structuredContent"]
    assert exported["wine_count"] == 2
    assert exported["total_bottles"] == 8

    barolo_file = data_dir / "wines" / f"{barolo['id']}.json"
    chablis_file = data_dir / "wines" / f"{chablis['id']}.json"
    assert barolo_file.exists() and chablis_file.exists()
    stored = json.loads(barolo_file.read_text(encoding="utf-8"))
    assert stored["bottle_count"] == 5
    assert stored["drink_until"] == "2032-12"
    assert stored["tastings"][0]["notes"].startswith("Tar, roses")

    backup = json.loads(export_path.read_text(encoding="utf-8"))
    assert backup["wine_count"] == 2
    assert backup["total_bottles"] == 8
    assert {wine["id"] for wine in backup["wines"]} == {barolo["id"], chablis["id"]}


def test_server_survives_bad_json_and_reports_tool_errors(tmp_path):
    responses, process = run_server(
        tmp_path / "cellar-data",
        [
            initialize(1),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            tool(3, "get_wine", {"wine_id": "w-0000000000"}),
            {"jsonrpc": "2.0", "id": 4, "method": "ping"},
        ],
    )
    assert process.stderr == ""
    by_id = {response["id"]: response for response in responses}
    assert by_id[2] == {"jsonrpc": "2.0", "id": 2, "result": {}}
    assert by_id[3]["result"]["isError"] is True
    assert "no wine found" in by_id[3]["result"]["content"][0]["text"]
    assert by_id[4] == {"jsonrpc": "2.0", "id": 4, "result": {}}


def test_server_reports_parse_errors_without_crashing(tmp_path):
    payload = "{not valid json}\n" + json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}) + "\n"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    process = subprocess.run(
        [sys.executable, "-m", "wine_cellar_mcp", "--data-dir", str(tmp_path / "cellar-data")],
        input=payload,
        text=True,
        capture_output=True,
        cwd=str(ROOT),
        env=env,
        timeout=60,
    )
    assert process.returncode == 0, process.stderr
    responses = [json.loads(line) for line in process.stdout.splitlines() if line.strip()]
    assert len(responses) == 2
    assert responses[0]["error"]["code"] == -32700
    assert responses[1] == {"jsonrpc": "2.0", "id": 1, "result": {}}


def test_csv_import_through_stdio(tmp_path):
    data_dir = tmp_path / "cellar-data"
    csv_path = tmp_path / "spreadsheet.csv"
    csv_path.write_text(
        "Wine Name,Year,Winery,Type,Bottle Count,Drink From,Drink Until,Price\n"
        "Barolo,2019,Giacomo Conterno,red,2,2026-01,2032-12,85\n",
        encoding="utf-8",
    )
    responses, process = run_server(
        data_dir,
        [
            initialize(1),
            tool(2, "import_csv", {"csv_path": str(csv_path), "dry_run": True}),
            tool(3, "import_csv", {"csv_path": str(csv_path)}),
            tool(4, "list_wines", {"as_of": "2026-12-10"}),
            tool(5, "cellar_summary", {"as_of": "2026-12-10"}),
        ],
    )
    assert process.stderr == ""
    by_id = {response["id"]: response for response in responses}

    preview = by_id[2]["result"]["structuredContent"]
    assert preview["ok"] is True
    assert preview["imported_count"] == 0
    assert preview["candidate_count"] == 1

    imported = by_id[3]["result"]["structuredContent"]
    assert imported["ok"] is True
    assert imported["imported_count"] == 1
    assert imported["wines"][0]["name"] == "Barolo"

    listed = by_id[4]["result"]["structuredContent"]
    assert listed["count"] == 1
    assert listed["wines"][0]["ready"] is True

    summary = by_id[5]["result"]["structuredContent"]
    assert summary["total_bottles"] == 2
    assert summary["value_by_currency"] == {"USD": 170.0}
    assert len(list((data_dir / "wines").glob("w-*.json"))) == 1
