"""
tests/test_db.py — Tests for the database schema.

These tests use the in-memory `db` fixture from conftest.py. They verify that
create_tables() produces all 12 expected tables — nothing more at this stage.
"""


def test_all_tables_created(db):
    """
    Verify that all 12 required tables are present after create_tables() runs.

    sqlite_master is SQLite's internal catalog of all database objects.
    We filter by type='table' to get only table names (not indexes or views).
    """
    cursor = db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = [row[0] for row in cursor.fetchall()]

    assert "book_names"              in tables
    assert "verses_mt"               in tables
    assert "words_mt"                in tables
    assert "verses_lxx"              in tables
    assert "words_lxx"               in tables
    assert "verses_translations"     in tables
    assert "verse_map"               in tables
    assert "divergences"             in tables
    assert "hebrew_greek_alignment"  in tables
    assert "claims"                  in tables
    assert "claim_coverage"          in tables
    assert "claim_examination"       in tables
