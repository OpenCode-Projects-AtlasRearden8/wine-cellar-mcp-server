from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wine_cellar_mcp.server import WineCellarMCPServer  # noqa: E402
from wine_cellar_mcp.store import WineStore  # noqa: E402


@pytest.fixture()
def store(tmp_path: Path) -> WineStore:
    return WineStore(tmp_path / "cellar-data")


@pytest.fixture()
def server(store: WineStore) -> WineCellarMCPServer:
    return WineCellarMCPServer(store)
