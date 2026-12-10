from __future__ import annotations

import io
import json

from wine_cellar_mcp.server import TOOLS, WineCellarMCPServer, run_stdio


def request(server: WineCellarMCPServer, method: str, params=None, request_id=1):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return server.dispatch(message)


def call_tool(server: WineCellarMCPServer, name: str, arguments=None):
    return request(server, "tools/call", {"name": name, "arguments": arguments or {}})["result"]


def add_barolo(server: WineCellarMCPServer, **overrides):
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
        "acquired_on": "2024-05-01",
    }
    arguments.update(overrides)
    result = call_tool(server, "add_wine", arguments)
    assert result["isError"] is False
    return result["structuredContent"]["wine"]["id"]


def test_initialize_and_tools_list(server: WineCellarMCPServer):
    init = request(
        server,
        "initialize",
        {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
    )
    result = init["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["capabilities"]["tools"] == {"listChanged": False}
    assert result["serverInfo"]["name"] == "wine-cellar"
    assert "local" in result["instructions"].lower()

    default_init = request(server, "initialize", {}, request_id=2)
    assert default_init["result"]["protocolVersion"] == "2025-06-18"

    unsupported = request(server, "initialize", {"protocolVersion": "1999-01-01"}, request_id=3)
    assert unsupported["result"]["protocolVersion"] == "2025-06-18"

    listing = request(server, "tools/list", request_id=4)
    names = [tool["name"] for tool in listing["result"]["tools"]]
    assert names == [tool["name"] for tool in TOOLS]
    assert names == [
        "add_wine",
        "import_csv",
        "add_bottles",
        "remove_bottles",
        "set_drink_window",
        "log_tasting",
        "get_wine",
        "list_wines",
        "list_ready_to_drink",
        "cellar_summary",
        "export_json",
    ]


def test_ping_notifications_and_empty_collections(server: WineCellarMCPServer):
    assert request(server, "ping")["result"] == {}
    assert server.dispatch({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert server.dispatch({"jsonrpc": "2.0", "method": "notifications/cancelled"}) is None
    assert request(server, "resources/list")["result"] == {"resources": []}
    assert request(server, "resources/templates/list")["result"] == {"resourceTemplates": []}
    assert request(server, "prompts/list")["result"] == {"prompts": []}
    assert request(server, "logging/setLevel", {"level": "info"})["result"] == {}


def test_protocol_shape_errors(server: WineCellarMCPServer):
    unknown = request(server, "does/not/exist")
    assert unknown["error"]["code"] == -32601

    missing_params = request(server, "tools/call")
    assert missing_params["error"]["code"] == -32602

    bad_arguments = request(server, "tools/call", {"name": "add_wine", "arguments": []})
    assert bad_arguments["error"]["code"] == -32602

    empty_batch = server.dispatch([])
    assert empty_batch["error"]["code"] == -32600

    no_method = server.dispatch({"jsonrpc": "2.0", "id": 4})
    assert no_method["error"]["code"] == -32600


def test_add_get_and_list_wines(server: WineCellarMCPServer):
    wine_id = add_barolo(server)

    got = call_tool(server, "get_wine", {"wine_id": wine_id, "as_of": "2026-12-10"})
    assert got["isError"] is False
    assert got["structuredContent"]["wine"]["name"] == "Barolo Cascina Francia"
    assert got["structuredContent"]["analysis"]["status"] == "ready"

    listed = call_tool(server, "list_wines", {"as_of": "2026-12-10"})
    content = listed["structuredContent"]
    assert content["count"] == 1
    assert content["wines"][0]["id"] == wine_id
    assert content["wines"][0]["ready"] is True

    filtered = call_tool(server, "list_wines", {"status": "not_yet", "as_of": "2026-12-10"})
    assert filtered["structuredContent"]["count"] == 0


def test_import_csv_tool(server: WineCellarMCPServer, tmp_path):
    csv_path = tmp_path / "cellar.csv"
    csv_path.write_text(
        "Wine,Year,Bottle Count,Drink From,Drink Until\n"
        "Barolo,2019,2,2026-01,2032-12\n",
        encoding="utf-8",
    )
    preview = call_tool(server, "import_csv", {"csv_path": str(csv_path), "dry_run": True})
    assert preview["isError"] is False
    assert preview["structuredContent"]["ok"] is True
    assert preview["structuredContent"]["imported_count"] == 0
    assert preview["structuredContent"]["candidate_count"] == 1

    imported = call_tool(server, "import_csv", {"csv_path": str(csv_path)})
    assert imported["isError"] is False
    assert imported["structuredContent"]["imported_count"] == 1

    listed = call_tool(server, "list_wines", {"as_of": "2026-12-10"})
    assert listed["structuredContent"]["count"] == 1
    assert listed["structuredContent"]["wines"][0]["name"] == "Barolo"

    bad = call_tool(server, "import_csv", {"csv_path": str(tmp_path / "nope.csv")})
    assert bad["isError"] is True
    assert "not found" in bad["content"][0]["text"]


def test_bottle_movement_and_window_tools(server: WineCellarMCPServer):
    wine_id = add_barolo(server)

    added = call_tool(server, "add_bottles", {"wine_id": wine_id, "quantity": 4, "note": "Auction case"})
    assert added["structuredContent"]["bottle_count"] == 6
    assert added["structuredContent"]["event"]["type"] == "add"

    removed = call_tool(
        server,
        "remove_bottles",
        {"wine_id": wine_id, "quantity": 2, "reason": "Gift", "removed_on": "2026-11-15"},
    )
    assert removed["structuredContent"]["bottle_count"] == 4
    assert removed["structuredContent"]["event"]["date"] == "2026-11-15"

    too_many = call_tool(server, "remove_bottles", {"wine_id": wine_id, "quantity": 10})
    assert too_many["isError"] is True
    assert "cannot remove" in too_many["content"][0]["text"]

    changed = call_tool(
        server,
        "set_drink_window",
        {"wine_id": wine_id, "drink_from": "2027-03", "drink_until": "2035-06", "as_of": "2026-12-10"},
    )
    assert changed["structuredContent"]["wine"]["drink_from"] == "2027-03"
    assert changed["structuredContent"]["analysis"]["status"] == "not_yet"
    assert changed["structuredContent"]["analysis"]["months_until_ready"] == 3

    cleared = call_tool(server, "set_drink_window", {"wine_id": wine_id, "drink_from": "", "drink_until": ""})
    assert cleared["structuredContent"]["wine"]["drink_from"] is None
    assert cleared["structuredContent"]["wine"]["drink_until"] is None


def test_tasting_ready_list_and_summary(server: WineCellarMCPServer):
    wine_id = add_barolo(server)
    call_tool(server, "add_bottles", {"wine_id": wine_id, "quantity": 3})

    tasting = call_tool(
        server,
        "log_tasting",
        {
            "wine_id": wine_id,
            "tasted_on": "2026-12-01",
            "rating": 5,
            "notes": "Tar and roses.",
            "consume_bottle": True,
        },
    )
    assert tasting["isError"] is False
    assert tasting["structuredContent"]["bottle_count"] == 4
    assert tasting["structuredContent"]["tasting"]["rating"] == 5

    ready = call_tool(server, "list_ready_to_drink", {"as_of": "2026-12-10"})
    content = ready["structuredContent"]
    assert content["count"] == 1
    assert content["total_bottles"] == 4
    assert content["wines"][0]["average_rating"] == 5.0

    summary = call_tool(server, "cellar_summary", {"as_of": "2026-12-10"})
    stats = summary["structuredContent"]
    assert stats["wine_count"] == 1
    assert stats["total_bottles"] == 4
    assert stats["ready_wines"] == 1
    assert stats["ready_bottles"] == 4
    assert stats["value_by_currency"] == {"USD": 340.0}

    get = call_tool(server, "get_wine", {"wine_id": wine_id, "as_of": "2026-12-10"})
    wine = get["structuredContent"]["wine"]
    assert len(wine["tastings"]) == 1
    assert [event["type"] for event in wine["bottle_events"]] == ["add", "add", "tasting"]


def test_tool_errors_are_returned_as_tool_results(server: WineCellarMCPServer):
    unknown = call_tool(server, "not_a_tool")
    assert unknown["isError"] is True
    assert "Unknown tool" in unknown["content"][0]["text"]

    missing = call_tool(server, "add_wine", {"vintage": 2019})
    assert missing["isError"] is True
    assert "missing required argument: name" in missing["content"][0]["text"]

    unknown_argument = call_tool(server, "add_wine", {"name": "X", "vintage": 2019, "colour": "red"})
    assert unknown_argument["isError"] is True
    assert "unknown argument" in unknown_argument["content"][0]["text"]

    invalid = call_tool(server, "add_wine", {"name": "X", "vintage": 1500})
    assert invalid["isError"] is True
    assert "vintage" in invalid["content"][0]["text"]

    missing_wine = call_tool(server, "get_wine", {"wine_id": "w-0000000000"})
    assert missing_wine["isError"] is True
    assert "no wine found" in missing_wine["content"][0]["text"]


def test_export_tool(server: WineCellarMCPServer, tmp_path):
    add_barolo(server)
    destination = tmp_path / "cellar.json"
    result = call_tool(server, "export_json", {"output_path": str(destination)})
    assert result["isError"] is False
    assert result["structuredContent"]["wine_count"] == 1
    payload = json.loads(destination.read_text(encoding="utf-8"))
    assert payload["wine_count"] == 1


def test_run_stdio_newline_protocol(server: WineCellarMCPServer):
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        "{not json}",
        "",
    ]
    stdout = io.StringIO()
    run_stdio(server, io.StringIO("\n".join(lines)), stdout)
    responses = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert len(responses) == 3
    assert responses[0] == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert responses[1]["id"] == 2
    assert len(responses[1]["result"]["tools"]) == len(TOOLS)
    assert responses[2]["error"] == {"code": -32700, "message": "Parse error"}


def test_batch_request(server: WineCellarMCPServer):
    response = server.dispatch(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
    )
    assert isinstance(response, list)
    assert len(response) == 2
    assert response[0]["result"] == {}
    assert response[1]["id"] == 2
