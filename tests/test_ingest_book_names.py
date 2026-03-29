import json
from berean.ingest.book_names import load_book_names

def test_load_book_names(db, tmp_path):
    seed_data = [
        {"book_id": "GEN", "name_en": "Genesis", "name_pl": "Księga Rodzaju",
         "name_he": "בראשית", "name_gr": "Γένεσις",
         "abbrev_en": "Gen", "abbrev_pl": "Rdz",
         "mt_order": 1, "lxx_order": 1, "total_chapters": 50},
        {"book_id": "DEU", "name_en": "Deuteronomy", "name_pl": "Księga Powtórzonego Prawa",
         "name_he": "דברים", "name_gr": "Δευτερονόμιον",
         "abbrev_en": "Deut", "abbrev_pl": "Pwt",
         "mt_order": 5, "lxx_order": 5, "total_chapters": 34}
    ]
    seed_file = tmp_path / "book_names.json"
    seed_file.write_text(json.dumps(seed_data), encoding="utf-8")

    load_book_names(db, seed_file)

    row = db.execute("SELECT * FROM book_names WHERE book_id = 'GEN'").fetchone()
    assert row["name_en"] == "Genesis"
    assert row["name_pl"] == "Księga Rodzaju"
    assert row["total_chapters"] == 50

def test_load_book_names_idempotent(db, tmp_path):
    """Running twice should not duplicate rows."""
    seed_data = [{"book_id": "GEN", "name_en": "Genesis", "name_pl": "Księga Rodzaju",
                  "name_he": "בראשית", "name_gr": "Γένεσις", "abbrev_en": "Gen",
                  "abbrev_pl": "Rdz", "mt_order": 1, "lxx_order": 1, "total_chapters": 50}]
    seed_file = tmp_path / "book_names.json"
    seed_file.write_text(json.dumps(seed_data), encoding="utf-8")

    load_book_names(db, seed_file)
    load_book_names(db, seed_file)

    count = db.execute("SELECT COUNT(*) FROM book_names").fetchone()[0]
    assert count == 1
