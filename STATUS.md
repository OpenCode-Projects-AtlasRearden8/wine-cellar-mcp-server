# Status

## What was built

`wine-cellar-mcp` is a local-first stdio Model Context Protocol server for home winemakers and small cellar keepers. It is written in Python with no runtime dependencies outside the standard library.

Included:

- Ten MCP tools: `add_wine`, `add_bottles`, `remove_bottles`, `set_drink_window`, `log_tasting`, `get_wine`, `list_wines`, `list_ready_to_drink`, `cellar_summary`, and `export_json`.
- Plain JSON storage with one file per wine vintage under `<data-dir>/wines/` and JSON backups under `<data-dir>/exports/`.
- Dated bottle-event history for additions, removals, and consumed tasting bottles.
- Month-precision drink windows with inclusive ready, not-yet, past-window, no-window, and empty statuses.
- Case-insensitive search across wine, producer, region, country, varietal, style, vintage, and location.
- Cellar summaries with bottle totals, ready counts, style counts, and value grouped by currency.
- JSON Schema 2020-12 contract in `schema/wine.schema.json`.
- README with copy-paste usage commands, MIT LICENSE, and Asdale Dynamics, LLC credit.
- Automated unit, schema, server-protocol, and subprocess integration tests.

## How to run

From the repository root, without installing:

```bash
python3 -m wine_cellar_mcp --data-dir ./cellar-data
```

Or install the console command:

```bash
python3 -m pip install -e .
wine-cellar-mcp --data-dir ./cellar-data
```

Run the tests:

```bash
python3 -m pip install -e ".[test]"
python3 -m pytest -q
```

The server reads newline-delimited JSON-RPC over stdin and writes responses to stdout. It waits for an MCP client. See `README.md` for a client configuration block and terminal smoke-test commands.

## Verification results

- `python3 -m pytest -q`: 36 tests passed.
- `python3 -m compileall -q wine_cellar_mcp tests`: passed.
- `python3 -m wine_cellar_mcp --version`: printed `wine-cellar-mcp 0.1.0`.
- JSON Schema self-check with `jsonschema.Draft202012Validator.check_schema`: passed.
- Manual stdio smoke session: `initialize`, `add_wine`, and `list_ready_to_drink` returned successful JSON-RPC responses and wrote a readable wine file.
- Editable install in a temporary virtual environment with `--no-build-isolation --no-deps`: console script and package import both reported version 0.1.0.
- Tests use temporary directories and run offline; no network access, keys, accounts, or personal data are involved.

## Known gaps

- Drink windows use month precision, not specific days.
- Bottle tracking is count-based with an event history; individual physical bottles are not assigned unique IDs.
- There is no spreadsheet import or export beyond the full JSON backup.
- There are no edit or delete tools for wine identity fields, and no undo command; bottle events preserve movement history.
- The server does not look up wines online, scan labels, or provide valuations beyond the purchase price stored by the user.
- It is single-user and local-only by design; there is no sync or multi-device merge.
- Search is a simple case-insensitive substring match, not fuzzy matching.
