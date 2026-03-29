"""
tests/conftest.py — Shared pytest fixtures.

pytest automatically discovers and loads this file before any test module runs.
Fixtures defined here are available to all tests in the tests/ directory without
any explicit import — pytest injects them by parameter name.
"""

import pytest
import sqlite3
from berean.db import create_tables


@pytest.fixture
def db():
    """
    In-memory SQLite database with all Berean tables.

    Uses ":memory:" so nothing is written to disk and the database is destroyed
    when the connection closes. Fast and isolated — ideal for unit tests.
    """
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    create_tables(conn)
    yield conn
    conn.close()


@pytest.fixture
def tmp_db(tmp_path):
    """
    File-based SQLite database for tests that need a real file path.

    tmp_path is a pytest built-in fixture that provides a temporary directory
    unique to each test invocation. The database is automatically cleaned up
    after the test session ends.
    """
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    create_tables(conn)
    yield conn
    conn.close()
