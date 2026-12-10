# Status

## What was built

`wine-cellar-mcp` is a local-first stdio Model Context Protocol server for home winemakers and small cellar keepers. It is written in Python and uses only the standard library at runtime.

Included:

- Eleven MCP tools: `add_wine`, `import_csv`, `add_bottles`, `remove_bottles`, `set_drink_window`, `log_tasting`, `get_wine`, `list_wines`, `list_ready_to_drink`, `cellar_summary`, and `export_json`.
- Plain JSON storage with one file per wine vintage under `<data-dir>/wines/` and JSON backups under `<data-dir>/exports/`.
- Local CSV spreadsheet import with header aliases, comma/semicolon/tab detection, unknown-column reporting, row-level errors, all-or-nothing validation, and a dry-run preview.
- Dated bottle-event history for additions, removals, and consumed tasting bottles. Bottle removal dates can be set explicitly.
- Month-precision drink windows with inclusive ready, not-yet, past-window, no-window, and empty statuses.
- Case-insensitive search across wine, producer, region, country, varietal, style, vintage, and location.
- Cellar summaries with bottle totals, ready counts, style counts, and value grouped by currency.
- JSON Schema 2020-12 contract in `schema/wine.schema.json`.
- README with copy-paste usage, import, backup, and troubleshooting sections.
- MIT LICENSE with the required Asdale Dynamics, LLC copyright line.
- Automated unit, schema, tool-schema, server-protocol, and subprocess integration tests.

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

The server reads newline-delimited JSON-RPC over stdin and writes responses to stdout. It waits for an MCP client. See `README.md` for client configuration, terminal smoke tests, and the CSV import workflow.

## Verification results

- `python3 -m pytest -q`: 43 tests passed.
- Test collection: 10 cellar tests, 4 integration tests, 5 schema tests, 11 server tests, and 13 store tests.
- `python3 -m compileall -q wine_cellar_mcp tests`: passed.
- `ruff check .`: passed with the project's Python 3.9-compatible Ruff configuration.
- `python3 -m build --no-isolation`: built the sdist and wheel successfully.
- `python3 -m wine_cellar_mcp --version`: printed `wine-cellar-mcp 0.1.0`.
- JSON Schema self-check with `jsonschema.Draft202012Validator.check_schema`: passed.
- Manual stdio smoke session: imported a two-row CSV after a dry-run preview, then listed ready wines and summarized the cellar with the expected bottle counts and currency totals.
- Editable install in a temporary virtual environment with `--no-build-isolation --no-deps`: console script, package import, and CSV header mapper all worked.
- Tests use temporary directories and run offline. No network access, keys, accounts, or personal data are involved.

## Known gaps

- CSV import expects a header row and reads `.csv` files only; `.xlsx` workbooks must be exported to CSV first.
- CSV import does not merge or skip duplicates against existing records. Preview first and avoid importing the same file twice.
- Imported rows with a blank `style` default to red.
- Drink windows use month precision, not specific days.
- Bottle tracking is count-based with an event history; individual physical bottles are not assigned unique IDs.
- There are no edit or delete tools for wine identity fields, and no undo command. Bottle events preserve movement history.
- The server does not look up wines online, scan labels, or provide valuations beyond the purchase price stored by the user.
- It is single-user and local-only by design; there is no sync or multi-device merge.
- Search is a simple case-insensitive substring match, not fuzzy matching.
- Date defaults use the local time zone, while stored creation timestamps use UTC.
