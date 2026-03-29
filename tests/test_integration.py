"""End-to-end integration test — runs against real ingested data.

Run with: pytest tests/test_integration.py -v -m integration
Requires: berean ingest all (or at minimum: seeds loaded)
"""
import pytest
from pathlib import Path

# Mark all tests in this module as integration tests
pytestmark = pytest.mark.integration


@pytest.fixture
def real_db():
    """Connect to the real database (not in-memory)."""
    from berean.config import DB_PATH
    if not DB_PATH.exists():
        pytest.skip("Database not found — run 'berean ingest all' first")
    from berean.db import get_connection, create_tables
    conn = get_connection(DB_PATH)
    create_tables(conn)
    yield conn
    conn.close()


def test_deut_32_8_end_to_end(real_db):
    """The ultimate test: parallel_lookup('Deuteronomy 32:8') returns complete data."""
    from berean.core.parallel import parallel_lookup

    result = parallel_lookup("Deuteronomy 32:8", real_db)

    # Reference
    assert result["reference"]["book"] == "DEU"
    assert result["reference"]["chapter"] == 32
    assert result["reference"]["verse"] == 8

    # MT data
    assert result["mt"] is not None, "MT data missing"
    assert len(result["mt"]["words"]) > 0, "MT words missing"

    # LXX data (if alignment exists)
    if result["lxx"] is not None:
        assert result["lxx"]["confidence"] in ("certain", "uncertain"), f"Unexpected confidence: {result['lxx']['confidence']}"
        assert len(result["lxx"]["words"]) > 0, "LXX words missing"

    # Translations
    assert len(result["translations"]) >= 1, "At least one translation should exist"

    # Divergence
    assert result["divergence"] is not None, "Divergence entry missing for DEU.32.8"
    assert result["divergence"]["category"] == "divine_council"


def test_genesis_1_1_basic(real_db):
    """Basic lookup for the first verse of the Bible."""
    from berean.core.parallel import parallel_lookup

    result = parallel_lookup("Genesis 1:1", real_db)
    assert result["reference"]["book"] == "GEN"
    assert result["mt"] is not None


def test_polish_reference(real_db):
    """Polish book names should work."""
    from berean.core.parallel import parallel_lookup

    result = parallel_lookup("Rdz 1:1", real_db)
    assert result["reference"]["book"] == "GEN"


def test_divergence_index_loaded(real_db):
    """The divergence index should have seed entries."""
    from berean.core.divergence import divergence_stats

    stats = divergence_stats(real_db)
    assert stats["total"] >= 13, f"Expected >= 13 divergences, got {stats['total']}"


def test_api_serves(real_db):
    """The API should respond to requests."""
    from fastapi.testclient import TestClient
    from berean.api.server import app, get_db_conn

    def override():
        yield real_db

    app.dependency_overrides[get_db_conn] = override
    client = TestClient(app)

    response = client.get("/api/lookup/DEU.32.8")
    assert response.status_code == 200
    data = response.json()
    assert data["reference"]["book"] == "DEU"

    response = client.get("/api/divergences")
    assert response.status_code == 200
    assert len(response.json()) >= 13

    response = client.get("/api/stats")
    assert response.status_code == 200

    response = client.get("/")
    assert response.status_code == 200  # index.html exists now

    app.dependency_overrides.clear()
