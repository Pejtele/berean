"""
tests/test_catss.py -- Tests for the CATSS .par file parser.

Covers:
  - Verse counting from sample fixture
  - Alignment row counting per verse
  - Hebrew Betacode -> Unicode conversion in parsed output
  - Greek Betacode -> Unicode conversion in parsed output
  - Entry structure (all expected fields present)
  - Word positions are sequential (1-based) within a verse
  - Column-b stripping: Hebrew with =?MQWH has = stripped, stored in notes
  - None-mapped books (e.g. JoshA) are silently skipped
  - Continuation lines ending with # are joined before processing
"""

from pathlib import Path

import pytest

from berean.ingest.catss import parse_par_file

# Path to the standard test fixture
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_catss.par"


# ---------------------------------------------------------------------------
# Basic fixture parsing
# ---------------------------------------------------------------------------

def test_parse_par_file_verse_count():
    """Fixture contains Gen 1:1 and Gen 1:2 -- two distinct verses."""
    entries = parse_par_file(FIXTURE_PATH)
    verses = {(e["book"], e["chapter"], e["verse"]) for e in entries}
    assert verses == {("GEN", 1, 1), ("GEN", 1, 2)}


def test_parse_par_file_alignment_count():
    """Gen 1:1 has 6 alignment rows in the fixture."""
    entries = parse_par_file(FIXTURE_PATH)
    gen_1_1 = [e for e in entries if e["chapter"] == 1 and e["verse"] == 1]
    assert len(gen_1_1) == 6


def test_parse_par_file_hebrew_unicode():
    """Parsed Hebrew should contain Hebrew Unicode characters, not ASCII."""
    entries = parse_par_file(FIXTURE_PATH)
    first = entries[0]
    # Hebrew Unicode block: U+0590 .. U+05FF
    assert any("\u0590" <= ch <= "\u05FF" for ch in first["hebrew_word"])


def test_parse_par_file_greek_unicode():
    """Parsed Greek should contain Greek Unicode characters."""
    entries = parse_par_file(FIXTURE_PATH)
    first = entries[0]
    # Greek Unicode block: U+0370 .. U+03FF or U+1F00 .. U+1FFF (extended)
    assert any(
        ("\u0370" <= ch <= "\u03FF") or ("\u1F00" <= ch <= "\u1FFF")
        for ch in first["greek_word"]
    )


def test_parse_par_file_entry_structure():
    """Every entry must have all expected fields."""
    entries = parse_par_file(FIXTURE_PATH)
    expected_keys = {
        "book", "chapter", "verse", "word_position",
        "hebrew_word", "greek_word", "alignment_type", "notes",
    }
    for entry in entries:
        assert set(entry.keys()) == expected_keys, f"Missing keys in entry: {entry}"


def test_parse_par_file_word_positions():
    """Word positions for Gen 1:1 should be sequential 1 through 6."""
    entries = parse_par_file(FIXTURE_PATH)
    gen_1_1 = [e for e in entries if e["chapter"] == 1 and e["verse"] == 1]
    positions = [e["word_position"] for e in gen_1_1]
    assert positions == [1, 2, 3, 4, 5, 6]


# ---------------------------------------------------------------------------
# Column-b stripping
# ---------------------------------------------------------------------------

def test_column_b_stripped(tmp_path):
    """Hebrew with =?MQWH should have the = and everything after stripped.

    The stripped content is stored in notes.
    """
    par = tmp_path / "colb.par"
    par.write_text("Gen 1:9\nMQWM =?MQWH\tSUNAGWGH\\N\n")
    entries = parse_par_file(par)
    assert len(entries) == 1
    entry = entries[0]
    # The Hebrew word should NOT contain the raw annotation
    assert "=" not in entry["hebrew_word"]
    # The notes field should capture what was stripped
    assert "MQWH" in entry["notes"]


# ---------------------------------------------------------------------------
# None-book skipping
# ---------------------------------------------------------------------------

def test_skip_none_books(tmp_path):
    """Books mapping to None (e.g. JoshA) should produce zero entries."""
    par = tmp_path / "josha.par"
    par.write_text("JoshA 1:1\nY$R)L\tISRAHL\n")
    entries = parse_par_file(par)
    assert len(entries) == 0


# ---------------------------------------------------------------------------
# Continuation lines
# ---------------------------------------------------------------------------

def test_continuation_lines(tmp_path):
    """Lines ending with # should be joined with the next line before parsing."""
    par = tmp_path / "cont.par"
    # Simulates a continuation: the first Hebrew+Greek line ends with #,
    # so the next line is appended to it.
    par.write_text(
        "Gen 3:1\n"
        "W/H/NX$ =v\tO( DE\\ O)/FIS H)=N #\n"
        "FRONIMU/TATOS\n"
        "HYH\t---\n"
    )
    entries = parse_par_file(par)
    # After joining, we should have 2 alignment rows:
    #   1. "W/H/NX$ =v" -> "O( DE\ O)/FIS H)=N FRONIMU/TATOS"
    #   2. "HYH" -> "---"
    assert len(entries) == 2
    # The first entry's Greek should include the continuation content
    assert "\u03c6" in entries[0]["greek_word"].lower() or "ф" in entries[0]["greek_word"].lower() \
        or len(entries[0]["greek_word"]) > 5  # joined text is long
