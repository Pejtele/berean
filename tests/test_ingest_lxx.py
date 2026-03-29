from pathlib import Path
from berean.ingest.lxx import ingest_lxx_from_csvs

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "lxx_sample"


def test_lxx_verse_level(db):
    ingest_lxx_from_csvs(db, FIXTURE_DIR)
    row = db.execute(
        "SELECT * FROM verses_lxx WHERE book='GEN' AND chapter=1 AND verse=1"
    ).fetchone()
    assert row is not None
    assert "ἀρχῇ" in row["greek_text"]


def test_lxx_word_count_verse_1(db):
    ingest_lxx_from_csvs(db, FIXTURE_DIR)
    words = db.execute(
        "SELECT * FROM words_lxx WHERE book='GEN' AND chapter=1 AND verse=1 ORDER BY word_position"
    ).fetchall()
    # Words 1-10 belong to Gen 1:1 (verse 2 starts at word 11)
    assert len(words) == 10


def test_lxx_word_data(db):
    ingest_lxx_from_csvs(db, FIXTURE_DIR)
    words = db.execute(
        "SELECT * FROM words_lxx WHERE book='GEN' AND chapter=1 AND verse=1 ORDER BY word_position"
    ).fetchall()
    assert words[0]["greek_word"] == "Ἐν"
    assert words[0]["lxx_strongs_number"] == "G1722"
    assert words[0]["morphology"] == "P"
    assert words[0]["gloss_en"] == "In"


def test_lxx_verse_boundary(db):
    """Gen 1:2 starts at word 11."""
    ingest_lxx_from_csvs(db, FIXTURE_DIR)
    words = db.execute(
        "SELECT * FROM words_lxx WHERE book='GEN' AND chapter=1 AND verse=2 ORDER BY word_position"
    ).fetchall()
    assert len(words) == 2  # words 11, 12
    assert words[0]["greek_word"] == "ἡ"


def test_lxx_verse_text_assembled(db):
    """Verse text should be all words joined with spaces."""
    ingest_lxx_from_csvs(db, FIXTURE_DIR)
    row = db.execute(
        "SELECT greek_text FROM verses_lxx WHERE book='GEN' AND chapter=1 AND verse=1"
    ).fetchone()
    assert row["greek_text"] == "Ἐν ἀρχῇ ἐποίησεν ὁ θεὸς τὸν οὐρανὸν καὶ τὴν γῆν"
