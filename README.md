# Wine Cellar MCP Server

A local-first [Model Context Protocol](https://modelcontextprotocol.io/) server for home winemakers and small cellar keepers whose bottle notes live in spreadsheets. Add wine vintages, track bottle counts, set drink windows, log tastings, and ask what is ready to drink, all through plain English in any MCP-capable assistant. Records are stored as readable JSON files on your own computer. No account, no cloud, no network calls.

Built and maintained by **Asdale Dynamics, LLC**.

## Why this exists

A typical spreadsheet row says "2019 Barolo, good 2026-2032, 6 left" and three years later nobody remembers which column was updated after the last bottle was opened. This server keeps the same information, but structured enough to answer "what should I open this weekend?" for a specific date, preserve a history of every bottle added or removed, and keep tasting notes attached to the right vintage.

## Features

- Add wine vintages with producer, region, grape, style, price, and storage location.
- Add or remove bottles and keep a dated bottle-event history.
- Set drink-from and drink-until months and see ready, waiting, past-window, and empty status.
- Log dated tastings with an optional 1-5 rating and optional bottle consumption.
- List what is ready to drink as of any date.
- Summarize the cellar: wine count, bottle count, ready bottles, status counts, styles, and value by currency.
- Export every wine to one JSON backup file.
- Use only the Python standard library at runtime.
- Run over local stdio; nothing is sent over a network.

## Requirements

- Python 3.9 or newer.
- An MCP-capable client (Claude Desktop, another desktop MCP client, or a local agent) for conversational use.

## Installation

Run directly from this folder without installing anything:

```bash
python3 -m wine_cellar_mcp --data-dir ./cellar-data
```

Or install the console command in editable mode:

```bash
python3 -m pip install -e .
wine-cellar-mcp --data-dir ./cellar-data
```

For the test suite:

```bash
python3 -m pip install -e ".[test]"
python3 -m pytest -q
```

## Usage

Start the server from the repository root with a local data directory:

```bash
python3 -m wine_cellar_mcp --data-dir ./cellar-data
```

The server speaks newline-delimited JSON-RPC over stdio, so it normally waits for an MCP client. Add it to your MCP client configuration like this, using an absolute path for the data directory:

```json
{
  "mcpServers": {
    "wine-cellar": {
      "command": "python3",
      "args": [
        "-m",
        "wine_cellar_mcp",
        "--data-dir",
        "/absolute/path/to/cellar-data"
      ]
    }
  }
}
```

If you installed the console script, set `command` to `wine-cellar-mcp` and keep only the data directory arguments:

```json
{
  "mcpServers": {
    "wine-cellar": {
      "command": "wine-cellar-mcp",
      "args": ["--data-dir", "/absolute/path/to/cellar-data"]
    }
  }
}
```

Smoke-test the protocol from a terminal without a client:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"terminal","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | python3 -m wine_cellar_mcp --data-dir ./cellar-data
```

You should see one JSON response for `initialize` and one list of ten tools.

Add a wine and ask what is ready on a specific date:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"terminal","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"add_wine","arguments":{"name":"Barolo Cascina Francia","vintage":2019,"producer":"Giacomo Conterno","region":"Piedmont","country":"Italy","varietal":"Nebbiolo","style":"red","drink_from":"2026-01","drink_until":"2032-12","bottles":2,"purchase_price":85,"currency":"USD","location":"Basement rack A3","acquired_on":"2024-05-01"}}}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"list_ready_to_drink","arguments":{"as_of":"2026-12-10"}}}' \
  | python3 -m wine_cellar_mcp --data-dir ./cellar-data
```

Then ask your assistant things like:

- "Add my 2019 Barolo Cascina Francia from Giacomo Conterno, two bottles, drink 2026 through 2032, rack A3, 85 dollars each."
- "I bought four more of the Barolo at auction today. Add them."
- "Log that we opened one Barolo on December 1, rated it 5, tar and roses, and take it off the count."
- "Which bottles are ready to drink tonight?"
- "Show me everything that is not ready yet."
- "Search my cellar for Chablis."
- "Give me a summary of the cellar and its value."
- "Export the whole cellar to a JSON backup."

### Tools

| Tool | What it does |
| --- | --- |
| `add_wine` | Add one wine vintage with producer, style, drink window, bottle count, price, and location. |
| `add_bottles` | Increase the bottle count and record a dated add event. |
| `remove_bottles` | Decrease the bottle count for gifts, breakage, or sales and record a dated remove event. |
| `set_drink_window` | Set or change the drink-from and drink-until months; an empty string clears one side. |
| `log_tasting` | Add a dated tasting note and optional 1-5 rating; optionally consume one bottle. |
| `get_wine` | Return the full record, bottle history, tasting history, and current analysis. |
| `list_wines` | List wines with status, optionally filtered by status or searched by text. |
| `list_ready_to_drink` | List wines with bottles in hand whose window includes the requested date. |
| `cellar_summary` | Return wine and bottle totals, ready counts, status counts, styles, and value. |
| `export_json` | Write every wine to one JSON backup file. |

### Where your data lives

The server writes one plain JSON file per wine vintage:

```text
cellar-data/
  wines/
    w-1a2b3c4d5e.json
    w-6f7a8b9c0d.json
  exports/
    cellar-export-20261210T020500Z.json
```

You can open, copy, back up, or delete those files with any text editor. Set `WINE_CELLAR_DIR` instead of `--data-dir` if you prefer an environment variable:

```bash
WINE_CELLAR_DIR=/absolute/path/to/cellar-data python3 -m wine_cellar_mcp
```

The default data directory is `~/.local/share/wine-cellar`.

### Drink windows and status

Drink windows use month precision and are inclusive. A wine with `drink_from` set to `2026-01` and `drink_until` set to `2032-12` is ready from January 2026 through December 2032.

The server reports one status per wine:

- `ready`: bottles are in hand and the current month is inside the window.
- `not_yet`: the window starts in a future month.
- `past_window`: the window ended in an earlier month.
- `no_window`: no drink window has been set.
- `empty`: the bottle count is zero.

`list_ready_to_drink` only includes wines with status `ready`. Use the optional `as_of` argument with a `YYYY-MM-DD` date to test a future evening or to make a report reproducible. Without `as_of`, the server uses today's date in UTC.

### Bottle history and tastings

Every bottle change is recorded in `bottle_events` with an id, type (`add`, `remove`, or `tasting`), quantity, date, optional note, and creation timestamp. `log_tasting` only subtracts a bottle when `consume_bottle` is `true`; the default is `false` so you can save a note without changing the count. Removing more bottles than remain is rejected instead of producing a negative count.

### Example record

A stored wine looks like this (trimmed for readability):

```json
{
  "schema_version": 1,
  "id": "w-1a2b3c4d5e",
  "name": "Barolo Cascina Francia",
  "producer": "Giacomo Conterno",
  "vintage": 2019,
  "style": "red",
  "drink_from": "2026-01",
  "drink_until": "2032-12",
  "bottle_count": 5,
  "bottle_size_ml": 750,
  "purchase_price": 85.0,
  "currency": "USD",
  "bottle_events": [
    {
      "id": "e-0a1b2c3d4e",
      "type": "add",
      "quantity": 2,
      "date": "2024-05-01",
      "note": "Initial cellar entry",
      "created_at": "2026-11-01T14:00:00Z"
    }
  ],
  "tastings": []
}
```

## Schema

The stored wine format is documented in [`schema/wine.schema.json`](schema/wine.schema.json) using JSON Schema 2020-12. The schema test suite validates wines written by the store, including bottle events and tastings, against that file.

## Tests

The tests cover input validation, drink-window math, storage, JSON schema conformance, the MCP request handler, the stdio loop, and full subprocess integration sessions:

```bash
python3 -m pytest -q
```

Tests run offline and use temporary directories. No network, credentials, or personal data are required.

## Scope and privacy

This server is deliberately small. It does not look up wines online, scrape labels, score wines, manage recipes, or sync between devices. It has no network code, no telemetry, and no accounts. It only reads and writes the local data directory you choose. Copy that directory to back it up.

## License

MIT. See [LICENSE](LICENSE).

Copyright (c) 2026 Asdale Dynamics, LLC.
