from pathlib import Path
from berean.ingest.translations import parse_osis_milestone, parse_brenton_usfx

FIXTURE_KJV = Path(__file__).parent / "fixtures" / "sample_kjv.xml"
FIXTURE_GDANSKA = Path(__file__).parent / "fixtures" / "sample_gdanska.xml"
FIXTURE_BRENTON = Path(__file__).parent / "fixtures" / "sample_brenton.xml"


def test_parse_kjv(db):
    parse_osis_milestone(db, FIXTURE_KJV, "KJV", "en")
    row = db.execute(
        "SELECT * FROM verses_translations WHERE book='GEN' AND chapter=1 AND verse=1 AND translation_id='KJV'"
    ).fetchone()
    assert row is not None
    assert "beginning" in row["verse_text"].lower()
    assert row["language"] == "en"


def test_parse_kjv_transchange(db):
    """transChange elements should be included in the text."""
    parse_osis_milestone(db, FIXTURE_KJV, "KJV", "en")
    row = db.execute(
        "SELECT * FROM verses_translations WHERE book='GEN' AND chapter=1 AND verse=2 AND translation_id='KJV'"
    ).fetchone()
    assert "was" in row["verse_text"]


def test_parse_kjv_deut(db):
    """Multi-book OSIS file should parse all books."""
    parse_osis_milestone(db, FIXTURE_KJV, "KJV", "en")
    row = db.execute(
        "SELECT * FROM verses_translations WHERE book='DEU' AND chapter=32 AND verse=8"
    ).fetchone()
    assert row is not None
    assert "most High" in row["verse_text"]


def test_parse_gdanska(db):
    parse_osis_milestone(db, FIXTURE_GDANSKA, "BG", "pl")
    row = db.execute(
        "SELECT * FROM verses_translations WHERE book='GEN' AND chapter=1 AND verse=1 AND translation_id='BG'"
    ).fetchone()
    assert row is not None
    assert "początku" in row["verse_text"]
    assert row["language"] == "pl"


def test_parse_brenton(db):
    parse_brenton_usfx(db, FIXTURE_BRENTON)
    row = db.execute(
        "SELECT * FROM verses_translations WHERE book='GEN' AND chapter=1 AND verse=1 AND translation_id='Brenton'"
    ).fetchone()
    assert row is not None
    assert "beginning" in row["verse_text"].lower()
    assert row["language"] == "en"


def test_parse_brenton_verse_2(db):
    parse_brenton_usfx(db, FIXTURE_BRENTON)
    row = db.execute(
        "SELECT * FROM verses_translations WHERE book='GEN' AND chapter=1 AND verse=2 AND translation_id='Brenton'"
    ).fetchone()
    assert row is not None
    assert "unsightly" in row["verse_text"]
