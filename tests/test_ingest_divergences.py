import json
from berean.ingest.divergences import load_divergences


def test_load_divergences(db, tmp_path):
    seed = [{"reference": "DEU.32.8", "category": "divine_council",
             "mt_reading": "sons of Israel", "mt_reading_pl": "synów Izraela",
             "lxx_reading": "angels of God", "lxx_reading_pl": "aniołów Bożych",
             "dss_witness": "4QDeutj supports LXX", "targum_reading": None,
             "sp_reading": None, "nt_citation": None, "nt_follows": None,
             "scholarly_consensus": "LXX original", "scholarly_consensus_pl": "",
             "notes": "Key text", "notes_pl": ""}]
    f = tmp_path / "divergences.json"
    f.write_text(json.dumps(seed), encoding="utf-8")

    load_divergences(db, f)
    row = db.execute("SELECT * FROM divergences WHERE reference = 'DEU.32.8'").fetchone()
    assert row["category"] == "divine_council"
    assert row["dss_witness"] == "4QDeutj supports LXX"


def test_load_divergences_idempotent(db, tmp_path):
    seed = [{"reference": "DEU.32.8", "category": "divine_council",
             "mt_reading": "test", "mt_reading_pl": "", "lxx_reading": "test",
             "lxx_reading_pl": "", "dss_witness": None, "targum_reading": None,
             "sp_reading": None, "nt_citation": None, "nt_follows": None,
             "scholarly_consensus": "", "scholarly_consensus_pl": "",
             "notes": None, "notes_pl": ""}]
    f = tmp_path / "divergences.json"
    f.write_text(json.dumps(seed), encoding="utf-8")

    load_divergences(db, f)
    load_divergences(db, f)
    count = db.execute("SELECT COUNT(*) FROM divergences").fetchone()[0]
    assert count == 1


def test_load_real_seed_file(db):
    """Test loading the actual seed file."""
    from pathlib import Path
    seed_path = Path(__file__).parent.parent / "data" / "seeds" / "divergences.json"
    load_divergences(db, seed_path)
    count = db.execute("SELECT COUNT(*) FROM divergences").fetchone()[0]
    assert count >= 13  # At least 13 entries
    # Check our key verse
    row = db.execute("SELECT * FROM divergences WHERE reference = 'DEU.32.8'").fetchone()
    assert row is not None
    assert row["category"] == "divine_council"
