"""Shared pytest fixtures."""

import sqlite3
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def tmp_db(tmp_path: Path) -> Path:
    """Create a temporary SQLite database initialised with schema.sql."""
    db_path = tmp_path / "test.db"
    schema_file = Path(__file__).resolve().parent.parent / "schema.sql"
    sql = schema_file.read_text(encoding="utf-8")
    conn = sqlite3.connect(str(db_path))
    conn.executescript(sql)
    conn.close()
    return db_path
