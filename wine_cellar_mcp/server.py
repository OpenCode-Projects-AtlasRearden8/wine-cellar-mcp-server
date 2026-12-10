"""MCP stdio server for a local wine cellar.

The server speaks newline-delimited JSON-RPC over standard input and output.
It uses only the Python standard library at runtime; all records live in plain
JSON files under the data directory chosen by the user.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, TextIO

from . import __version__
from .cellar import (
    STATUSES,
    STYLES,
    analyze_wine,
    cellar_summary,
    clean_text,
    resolve_as_of,
    summarize_wine,
)
from .errors import CellarError, ValidationError
from .store import WineStore

SERVER_NAME = "wine-cellar"
DEFAULT_PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_DATA_DIR = Path.home() / ".local" / "share" / "wine-cellar"

WINE_ID_PROPERTY = {
    "type": "string",
    "description": "Wine id such as w-1a2b3c4d5e, returned by add_wine or list_wines.",
}
AS_OF_PROPERTY = {
    "type": "string",
    "pattern": r"^\d{4}-\d{2}-\d{2}$",
    "description": "Optional date in YYYY-MM-DD format. Defaults to today in UTC.",
}
MONTH_PROPERTY = {
    "type": "string",
    "description": "Month in YYYY-MM format, for example 2028-10. A full YYYY-MM-DD date is also accepted.",
}


def _tool(
    name: str,
    description: str,
    properties: Dict[str, Any],
    required: Optional[List[str]] = None,
) -> Dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required or [],
            "additionalProperties": False,
        },
    }


TOOLS: List[Dict[str, Any]] = [
    _tool(
        "add_wine",
        "Add one wine vintage to the local cellar with its producer, style, drink window, bottle count, and storage location.",
        {
            "name": {"type": "string", "minLength": 1, "maxLength": 160, "description": "Wine name, e.g. 'Barolo Cascina Francia'."},
            "vintage": {
                "oneOf": [
                    {"type": "integer", "minimum": 1800, "maximum": 2100},
                    {"type": "string", "enum": ["NV", "nv", "Nv"]},
                ],
                "description": "Harvest year such as 2019, or NV for non-vintage.",
            },
            "producer": {"type": "string", "maxLength": 160, "description": "Winery or producer, e.g. 'Giacomo Conterno'."},
            "region": {"type": "string", "maxLength": 160, "description": "Region, e.g. 'Piedmont'."},
            "country": {"type": "string", "maxLength": 120, "description": "Country, e.g. 'Italy'."},
            "varietal": {"type": "string", "maxLength": 160, "description": "Grape or blend, e.g. 'Nebbiolo'."},
            "style": {"type": "string", "enum": list(STYLES), "default": "red"},
            "drink_from": dict(MONTH_PROPERTY, description="First month the wine should be opened, YYYY-MM."),
            "drink_until": dict(MONTH_PROPERTY, description="Last month the wine should be opened, YYYY-MM."),
            "bottles": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0, "description": "Bottles already owned."},
            "bottle_size_ml": {"type": "integer", "minimum": 1, "maximum": 15000, "default": 750},
            "location": {"type": "string", "maxLength": 200, "description": "Storage spot, e.g. 'Basement rack A3'."},
            "purchase_price": {"type": "number", "minimum": 0, "description": "Price paid per bottle. Optional."},
            "currency": {"type": "string", "minLength": 3, "maxLength": 3, "default": "USD"},
            "notes": {"type": "string", "description": "Free-form notes about the wine."},
            "acquired_on": {"type": "string", "description": "Date the first bottles arrived, YYYY-MM-DD. Defaults to today."},
            "as_of": AS_OF_PROPERTY,
        },
        ["name", "vintage"],
    ),
    _tool(
        "import_csv",
        "Import wine vintages from a local CSV spreadsheet export. Validates every row first and writes nothing if any row fails.",
        {
            "csv_path": {"type": "string", "maxLength": 1000, "description": "Path to a local CSV file with a header row."},
            "dry_run": {"type": "boolean", "default": False, "description": "When true, report what would be imported without writing records."},
        },
        ["csv_path"],
    ),
    _tool(
        "add_bottles",
        "Add bottles of an existing wine vintage and record a dated bottle event.",
        {
            "wine_id": WINE_ID_PROPERTY,
            "quantity": {"type": "integer", "minimum": 1, "maximum": 10000},
            "note": {"type": "string", "maxLength": 400, "description": "Optional note, e.g. 'Case from auction'."},
            "acquired_on": {"type": "string", "description": "Date the bottles arrived, YYYY-MM-DD. Defaults to today."},
        },
        ["wine_id", "quantity"],
    ),
    _tool(
        "remove_bottles",
        "Remove bottles from an existing wine vintage, such as gifts, breakage, or sales, and keep the count accurate.",
        {
            "wine_id": WINE_ID_PROPERTY,
            "quantity": {"type": "integer", "minimum": 1, "maximum": 10000},
            "reason": {"type": "string", "maxLength": 400, "description": "Optional reason, e.g. 'Gift' or 'Broken bottle'."},
            "removed_on": {"type": "string", "description": "Date the bottles left the cellar, YYYY-MM-DD. Defaults to today."},
        },
        ["wine_id", "quantity"],
    ),
    _tool(
        "set_drink_window",
        "Set or change the drink-from and drink-until months for a wine. Pass an empty string to clear one side.",
        {
            "wine_id": WINE_ID_PROPERTY,
            "drink_from": dict(MONTH_PROPERTY, description="First month to open, YYYY-MM. Empty string clears it."),
            "drink_until": dict(MONTH_PROPERTY, description="Last month to open, YYYY-MM. Empty string clears it."),
            "as_of": AS_OF_PROPERTY,
        },
        ["wine_id", "drink_from", "drink_until"],
    ),
    _tool(
        "log_tasting",
        "Log a dated tasting note and optional 1-5 rating for a wine, optionally consuming one bottle from the count.",
        {
            "wine_id": WINE_ID_PROPERTY,
            "tasted_on": {"type": "string", "description": "Tasting date in YYYY-MM-DD format."},
            "rating": {"type": "integer", "minimum": 1, "maximum": 5, "description": "Optional score from 1 to 5."},
            "notes": {"type": "string", "description": "Aroma, flavor, structure, pairing, or decanting notes."},
            "consume_bottle": {"type": "boolean", "default": False, "description": "When true, subtract one bottle from the count."},
        },
        ["wine_id", "tasted_on"],
    ),
    _tool(
        "get_wine",
        "Return one wine with its full bottle-event history, tasting history, and drink-window analysis.",
        {
            "wine_id": WINE_ID_PROPERTY,
            "as_of": AS_OF_PROPERTY,
        },
        ["wine_id"],
    ),
    _tool(
        "list_wines",
        "List wine vintages with bottle counts and ready-to-drink status, optionally filtered by status or searched by text.",
        {
            "status": {
                "type": "string",
                "enum": ["all", *STATUSES],
                "default": "all",
                "description": "Filter by ready, not_yet, past_window, no_window, empty, or all.",
            },
            "search": {"type": "string", "maxLength": 200, "description": "Case-insensitive text search across name, producer, region, varietal, style, vintage, and location."},
            "as_of": AS_OF_PROPERTY,
        },
    ),
    _tool(
        "list_ready_to_drink",
        "List wines with bottles in hand whose drink window includes the given date, with total ready bottles.",
        {"as_of": AS_OF_PROPERTY},
    ),
    _tool(
        "cellar_summary",
        "Summarize the whole cellar: wine and bottle totals, ready bottles, window status, styles, and value by currency.",
        {"as_of": AS_OF_PROPERTY},
    ),
    _tool(
        "export_json",
        "Write every wine to one JSON backup file. Defaults to <data-dir>/exports/.",
        {"output_path": {"type": "string", "maxLength": 1000, "description": "Optional .json path. Relative paths resolve from the current directory."}},
    ),
]


def _text_result(payload: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
        "structuredContent": payload,
        "isError": False,
    }


def _error_result(message: str) -> Dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _jsonrpc_error(request_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _required(arguments: Dict[str, Any], key: str) -> Any:
    if key not in arguments:
        raise ValidationError(f"missing required argument: {key}")
    return arguments[key]


class WineCellarMCPServer:
    """MCP request handler backed by a :class:`WineStore`."""

    def __init__(self, store: WineStore) -> None:
        self.store = store
        self.server_info = {"name": SERVER_NAME, "version": __version__}
        self.handlers = {
            "add_wine": self._add_wine,
            "import_csv": self._import_csv,
            "add_bottles": self._add_bottles,
            "remove_bottles": self._remove_bottles,
            "set_drink_window": self._set_drink_window,
            "log_tasting": self._log_tasting,
            "get_wine": self._get_wine,
            "list_wines": self._list_wines,
            "list_ready_to_drink": self._list_ready_to_drink,
            "cellar_summary": self._cellar_summary,
            "export_json": self._export_json,
        }
        self._tools_by_name = {tool["name"]: tool for tool in TOOLS}

    def dispatch(self, message: Any) -> Optional[Any]:
        if isinstance(message, list):
            if not message:
                return _jsonrpc_error(None, -32600, "Invalid Request")
            responses = [self.dispatch(item) for item in message]
            collected = [response for response in responses if response is not None]
            return collected or None
        if not isinstance(message, dict):
            return _jsonrpc_error(None, -32600, "Invalid Request")

        request_id = message.get("id")
        has_id = "id" in message
        method = message.get("method")
        if not isinstance(method, str):
            return None if not has_id else _jsonrpc_error(request_id, -32600, "Invalid Request")

        try:
            if method == "initialize":
                result = self._initialize(message.get("params") or {})
            elif method in ("notifications/initialized", "notifications/cancelled"):
                return None
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self._tools_call(message.get("params"))
            elif method in ("resources/list", "resources/templates/list"):
                result = {"resources": []} if method == "resources/list" else {"resourceTemplates": []}
            elif method == "prompts/list":
                result = {"prompts": []}
            elif method == "logging/setLevel":
                result = {}
            else:
                return None if not has_id else _jsonrpc_error(request_id, -32601, f"Method not found: {method}")
        except ValidationError as exc:
            return None if not has_id else _jsonrpc_error(request_id, -32602, str(exc))
        except Exception as exc:  # pragma: no cover - last-resort guard
            print(f"{SERVER_NAME}: unexpected error: {exc}", file=sys.stderr)
            return None if not has_id else _jsonrpc_error(request_id, -32603, "Internal error")

        if not has_id:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _initialize(self, params: Any) -> Dict[str, Any]:
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        protocol = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
        return {
            "protocolVersion": protocol,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"listChanged": False},
                "prompts": {"listChanged": False},
            },
            "serverInfo": self.server_info,
            "instructions": (
                "Local-first wine cellar. Add or import wine vintages, track bottles, set drink windows, "
                "log tastings, and ask what is ready to drink. All data stays in local JSON files."
            ),
        }

    def _tools_call(self, params: Any) -> Dict[str, Any]:
        if not isinstance(params, dict):
            raise ValidationError("tools/call params must be an object")
        name = params.get("name")
        if not isinstance(name, str) or not name:
            raise ValidationError("tools/call requires a tool name")
        arguments = params.get("arguments", {})
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise ValidationError("tool arguments must be an object")

        tool = self._tools_by_name.get(name)
        if tool is None:
            return _error_result(f"Unknown tool: {name}")

        allowed = set(tool["inputSchema"]["properties"])
        unknown = sorted(set(arguments) - allowed)
        if unknown:
            return _error_result("unknown argument(s): " + ", ".join(unknown))

        try:
            payload = self.handlers[name](arguments)
        except CellarError as exc:
            return _error_result(str(exc))
        return _text_result(payload)

    def _add_wine(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        wine = self.store.create_wine(
            name=_required(arguments, "name"),
            vintage=_required(arguments, "vintage"),
            producer=arguments.get("producer", ""),
            region=arguments.get("region", ""),
            country=arguments.get("country", ""),
            varietal=arguments.get("varietal", ""),
            style=arguments.get("style", "red"),
            drink_from=arguments.get("drink_from"),
            drink_until=arguments.get("drink_until"),
            bottles=arguments.get("bottles", 0),
            bottle_size_ml=arguments.get("bottle_size_ml", 750),
            location=arguments.get("location", ""),
            purchase_price=arguments.get("purchase_price"),
            currency=arguments.get("currency", "USD"),
            notes=arguments.get("notes", ""),
            acquired_on=arguments.get("acquired_on"),
        )
        return {
            "wine": wine,
            "analysis": analyze_wine(wine, resolve_as_of(arguments.get("as_of"))),
        }

    def _import_csv(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        return self.store.import_csv(
            csv_path=_required(arguments, "csv_path"),
            dry_run=arguments.get("dry_run", False),
        )

    def _add_bottles(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        wine, event = self.store.add_bottles(
            wine_id=_required(arguments, "wine_id"),
            quantity=_required(arguments, "quantity"),
            note=arguments.get("note", ""),
            acquired_on=arguments.get("acquired_on"),
        )
        return {
            "wine": wine,
            "event": event,
            "bottle_count": wine["bottle_count"],
        }

    def _remove_bottles(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        wine, event = self.store.remove_bottles(
            wine_id=_required(arguments, "wine_id"),
            quantity=_required(arguments, "quantity"),
            reason=arguments.get("reason", ""),
            removed_on=arguments.get("removed_on"),
        )
        return {
            "wine": wine,
            "event": event,
            "bottle_count": wine["bottle_count"],
        }

    def _set_drink_window(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        wine = self.store.set_drink_window(
            wine_id=_required(arguments, "wine_id"),
            drink_from=_required(arguments, "drink_from"),
            drink_until=_required(arguments, "drink_until"),
        )
        return {
            "wine": wine,
            "analysis": analyze_wine(wine, resolve_as_of(arguments.get("as_of"))),
        }

    def _log_tasting(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        wine, tasting = self.store.log_tasting(
            wine_id=_required(arguments, "wine_id"),
            tasted_on=_required(arguments, "tasted_on"),
            rating=arguments.get("rating"),
            notes=arguments.get("notes", ""),
            consume_bottle=arguments.get("consume_bottle", False),
        )
        return {
            "wine": wine,
            "tasting": tasting,
            "bottle_count": wine["bottle_count"],
        }

    def _get_wine(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        as_of = resolve_as_of(arguments.get("as_of"))
        wine = self.store.get(_required(arguments, "wine_id"))
        return {"wine": wine, "analysis": analyze_wine(wine, as_of)}

    def _list_wines(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        status = clean_text(arguments.get("status", "all"), "status", max_length=30).lower() or "all"
        if status != "all" and status not in STATUSES:
            raise ValidationError("status must be all, " + ", ".join(STATUSES))
        as_of = resolve_as_of(arguments.get("as_of"))
        wines = self.store.list(search=arguments.get("search"))
        summaries = [summarize_wine(wine, as_of) for wine in wines]
        if status != "all":
            summaries = [item for item in summaries if item["status"] == status]
        return {
            "as_of": as_of.isoformat(),
            "status": status,
            "count": len(summaries),
            "wines": summaries,
        }

    def _list_ready_to_drink(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        as_of = resolve_as_of(arguments.get("as_of"))
        wines = self.store.list()
        ready = [summarize_wine(wine, as_of) for wine in wines]
        ready = [item for item in ready if item["ready"]]
        return {
            "as_of": as_of.isoformat(),
            "count": len(ready),
            "total_bottles": sum(item["bottle_count"] for item in ready),
            "wines": ready,
        }

    def _cellar_summary(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        as_of = resolve_as_of(arguments.get("as_of"))
        return cellar_summary(self.store.list(), as_of)

    def _export_json(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        return self.store.export_json(arguments.get("output_path"))


def run_stdio(server: WineCellarMCPServer, stdin: TextIO, stdout: TextIO) -> None:
    """Serve newline-delimited JSON-RPC messages until input ends."""

    for raw_line in stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response: Any = _jsonrpc_error(None, -32700, "Parse error")
        else:
            response = server.dispatch(message)
        if response is None:
            continue
        stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
        stdout.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wine-cellar-mcp",
        description="Local-first stdio MCP server for a home wine cellar.",
    )
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("WINE_CELLAR_DIR"),
        help="Folder for plain JSON cellar files. Defaults to $WINE_CELLAR_DIR or ~/.local/share/wine-cellar.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    data_dir = Path(args.data_dir).expanduser() if args.data_dir else DEFAULT_DATA_DIR
    store = WineStore(data_dir)
    server = WineCellarMCPServer(store)
    try:
        run_stdio(server, sys.stdin, sys.stdout)
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
