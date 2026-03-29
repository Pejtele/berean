# tests/test_reference.py
import json
import tempfile
import pathlib
import pytest
from berean.core.reference import parse_reference
from berean.ingest.book_names import load_book_names


def _seed_books(db):
    """Insert minimal book data for testing."""
    data = [
        {"book_id": "GEN", "name_en": "Genesis", "name_pl": "Księga Rodzaju",
         "name_he": "בראשית", "name_gr": "Γένεσις", "abbrev_en": "Gen",
         "abbrev_pl": "Rdz", "mt_order": 1, "lxx_order": 1, "total_chapters": 50},
        {"book_id": "DEU", "name_en": "Deuteronomy", "name_pl": "Księga Powtórzonego Prawa",
         "name_he": "דברים", "name_gr": "Δευτερονόμιον", "abbrev_en": "Deut",
         "abbrev_pl": "Pwt", "mt_order": 5, "lxx_order": 5, "total_chapters": 34},
        {"book_id": "PSA", "name_en": "Psalms", "name_pl": "Psalmy",
         "name_he": "תהלים", "name_gr": "Ψαλμοί", "abbrev_en": "Ps",
         "abbrev_pl": "Ps", "mt_order": 19, "lxx_order": 19, "total_chapters": 150},
        {"book_id": "1SA", "name_en": "1 Samuel", "name_pl": "1 Księga Samuela",
         "name_he": "שמואל א", "name_gr": "Βασιλειῶν Αʹ", "abbrev_en": "1Sam",
         "abbrev_pl": "1Sm", "mt_order": 8, "lxx_order": 8, "total_chapters": 31},
    ]
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        json.dump(data, f)
        path = pathlib.Path(f.name)
    load_book_names(db, path)
    path.unlink()


def test_parse_english_full_name(db):
    _seed_books(db)
    result = parse_reference("Deuteronomy 32:8", db)
    assert result == [("DEU", 32, 8)]


def test_parse_english_abbreviation(db):
    _seed_books(db)
    result = parse_reference("Deut 32:8", db)
    assert result == [("DEU", 32, 8)]


def test_parse_polish_abbreviation(db):
    _seed_books(db)
    result = parse_reference("Pwt 32:8", db)
    assert result == [("DEU", 32, 8)]


def test_parse_polish_full_name(db):
    _seed_books(db)
    result = parse_reference("Księga Rodzaju 1:1", db)
    assert result == [("GEN", 1, 1)]


def test_parse_verse_range(db):
    _seed_books(db)
    result = parse_reference("Gen 1:1-3", db)
    assert result == [("GEN", 1, 1), ("GEN", 1, 2), ("GEN", 1, 3)]


def test_parse_case_insensitive(db):
    _seed_books(db)
    result = parse_reference("genesis 1:1", db)
    assert result == [("GEN", 1, 1)]


def test_parse_canonical_format(db):
    _seed_books(db)
    result = parse_reference("DEU.32.8", db)
    assert result == [("DEU", 32, 8)]


def test_parse_invalid_book(db):
    _seed_books(db)
    with pytest.raises(ValueError, match="Unknown book"):
        parse_reference("Foobar 1:1", db)


def test_parse_invalid_chapter(db):
    _seed_books(db)
    with pytest.raises(ValueError, match="chapter"):
        parse_reference("Gen 99:1", db)


def test_parse_numbered_book(db):
    _seed_books(db)
    result = parse_reference("1 Samuel 17:4", db)
    assert result == [("1SA", 17, 4)]


def test_parse_numbered_book_abbrev(db):
    _seed_books(db)
    result = parse_reference("1Sam 17:4", db)
    assert result == [("1SA", 17, 4)]
