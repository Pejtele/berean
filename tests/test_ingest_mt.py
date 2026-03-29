"""
tests/test_ingest_mt.py — Tests for the MT Hebrew ingestion pipeline.

Covers:
  - Verse-level parsing and storage
  - Word-level parsing and storage
  - Cantillation stripping vs. preservation
  - Strong's number normalization from various lemma formats
"""

import re
from pathlib import Path
from berean.ingest.mt import parse_mt_file

FIXTURE = Path(__file__).parent / "fixtures" / "sample_mt.xml"


def test_parse_mt_verses(db):
    parse_mt_file(db, FIXTURE)
    row = db.execute(
        "SELECT * FROM verses_mt WHERE book='GEN' AND chapter=1 AND verse=1"
    ).fetchone()
    assert row is not None
    assert "אֱלֹהִ" in row["hebrew_text"]


def test_parse_mt_words(db):
    parse_mt_file(db, FIXTURE)
    words = db.execute(
        "SELECT * FROM words_mt WHERE book='GEN' AND chapter=1 AND verse=1 ORDER BY word_position"
    ).fetchall()
    assert len(words) == 7  # Gen 1:1 has 7 Hebrew words
    assert words[0]["strongs_number"] == "H7225"   # bereshit (from b/7225)
    assert words[1]["strongs_number"] == "H1254a"  # bara (from "1254 a")
    assert words[2]["strongs_number"] == "H430"    # elohim


def test_parse_mt_cantillation_stripped(db):
    parse_mt_file(db, FIXTURE)
    row = db.execute(
        "SELECT * FROM verses_mt WHERE book='GEN' AND chapter=1 AND verse=1"
    ).fetchone()
    # hebrew_text should NOT contain cantillation marks (U+0591-U+05AF)
    assert not re.search(r'[\u0591-\u05AF]', row["hebrew_text"])
    # hebrew_text_cantillation SHOULD contain them
    assert re.search(r'[\u0591-\u05AF]', row["hebrew_text_cantillation"])


def test_parse_mt_second_verse(db):
    parse_mt_file(db, FIXTURE)
    row = db.execute(
        "SELECT * FROM verses_mt WHERE book='GEN' AND chapter=1 AND verse=2"
    ).fetchone()
    assert row is not None
    words = db.execute(
        "SELECT * FROM words_mt WHERE book='GEN' AND chapter=1 AND verse=2"
    ).fetchall()
    assert len(words) == 4


def test_parse_mt_strongs_normalization(db):
    """Test various Strong's number formats are normalized correctly."""
    parse_mt_file(db, FIXTURE)
    words = db.execute(
        "SELECT strongs_number FROM words_mt WHERE book='GEN' AND chapter=1 AND verse=1 ORDER BY word_position"
    ).fetchall()
    # b/7225 → H7225 (strip prefix)
    assert words[0]["strongs_number"] == "H7225"
    # 1254 a → H1254a (collapse space in suffix)
    assert words[1]["strongs_number"] == "H1254a"
    # 430 → H430 (simple case)
    assert words[2]["strongs_number"] == "H430"
    # 853 → H853
    assert words[3]["strongs_number"] == "H853"
    # d/8064 → H8064 (strip prefix)
    assert words[4]["strongs_number"] == "H8064"
    # c/853 → H853 (strip prefix)
    assert words[5]["strongs_number"] == "H853"
    # d/776 → H776
    assert words[6]["strongs_number"] == "H776"
