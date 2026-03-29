"""
tests/test_verse_map.py — Tests for the automated MT↔LXX verse alignment engine.

Each test inserts a minimal set of rows into the in-memory `db` fixture, calls
build_verse_map(), and then asserts that verse_map was populated correctly.

The `db` fixture (defined in conftest.py) provides an in-memory SQLite database
with all Berean tables already created and uses sqlite3.Row as the row_factory,
so columns are accessible by name.
"""

from berean.ingest.verse_map import build_verse_map


def test_identity_mapping(db):
    """Verses with same reference in both MT and LXX get identity mapping."""
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',1,1,'test')")
    db.execute("INSERT INTO verses_lxx (book,chapter,verse,greek_text) VALUES ('GEN',1,1,'test')")
    db.commit()

    build_verse_map(db)

    row = db.execute(
        "SELECT * FROM verse_map WHERE mt_book='GEN' AND mt_chapter=1 AND mt_verse=1"
    ).fetchone()
    assert row is not None
    assert row["confidence"] == "certain"
    assert row["mapping_type"] == "identity"
    assert row["lxx_book"] == "GEN"
    assert row["lxx_chapter"] == 1
    assert row["lxx_verse"] == 1


def test_psalm_simple_offset(db):
    """MT Psalm 11:1 should map to LXX Psalm 10:1 (simple -1 chapter offset in range 11-113)."""
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('PSA',11,1,'test')")
    db.execute("INSERT INTO verses_lxx (book,chapter,verse,greek_text) VALUES ('PSA',10,1,'test')")
    db.commit()

    build_verse_map(db)

    row = db.execute(
        "SELECT * FROM verse_map WHERE mt_book='PSA' AND mt_chapter=11 AND mt_verse=1"
    ).fetchone()
    assert row is not None
    assert row["lxx_chapter"] == 10
    assert row["lxx_verse"] == 1
    assert row["mapping_type"] == "systematic_offset"
    assert row["confidence"] == "certain"


def test_psalm_22_offset(db):
    """MT Psalm 22:16 → LXX Psalm 21:17 (important christological verse)."""
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('PSA',22,16,'test')")
    db.execute("INSERT INTO verses_lxx (book,chapter,verse,greek_text) VALUES ('PSA',21,17,'test')")
    db.commit()

    build_verse_map(db)

    row = db.execute(
        "SELECT * FROM verse_map WHERE mt_book='PSA' AND mt_chapter=22 AND mt_verse=16"
    ).fetchone()
    assert row is not None
    assert row["lxx_chapter"] == 21
    assert row["lxx_verse"] == 17


def test_unmapped_when_no_lxx(db):
    """MT verse with no LXX equivalent gets unmapped."""
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',99,99,'test')")
    db.commit()

    build_verse_map(db)

    row = db.execute(
        "SELECT * FROM verse_map WHERE mt_book='GEN' AND mt_chapter=99 AND mt_verse=99"
    ).fetchone()
    assert row is not None
    assert row["confidence"] == "unmapped"


def test_manual_override(db, tmp_path):
    """Manual overrides from JSON should be applied."""
    import json
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',1,1,'test')")
    db.execute("INSERT INTO verses_lxx (book,chapter,verse,greek_text) VALUES ('GEN',1,1,'test')")
    db.commit()

    overrides = [{"mt_book": "GEN", "mt_chapter": 1, "mt_verse": 1,
                  "lxx_book": "GEN", "lxx_chapter": 1, "lxx_verse": 1,
                  "confidence": "certain", "mapping_type": "manual",
                  "notes": "Test override"}]
    override_file = tmp_path / "overrides.json"
    override_file.write_text(json.dumps(overrides))

    build_verse_map(db, overrides_path=override_file)

    row = db.execute(
        "SELECT * FROM verse_map WHERE mt_book='GEN' AND mt_chapter=1 AND mt_verse=1"
    ).fetchone()
    assert row["mapping_type"] == "manual"
    assert row["notes"] == "Test override"


def test_idempotent(db):
    """Running twice should not duplicate entries."""
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',1,1,'test')")
    db.execute("INSERT INTO verses_lxx (book,chapter,verse,greek_text) VALUES ('GEN',1,1,'test')")
    db.commit()

    build_verse_map(db)
    build_verse_map(db)

    count = db.execute("SELECT COUNT(*) FROM verse_map").fetchone()[0]
    assert count == 1
