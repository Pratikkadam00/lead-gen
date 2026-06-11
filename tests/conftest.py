from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.core.database import get_connection, init_db


@pytest.fixture()
def temp_db(tmp_path: Path) -> sqlite3.Connection:
    conn = get_connection(tmp_path / "sales_agent_test.db")
    init_db(conn)
    yield conn
    conn.close()

