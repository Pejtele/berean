import json
from pathlib import Path

CONCEPTS_PATH = Path(__file__).parent.parent / "data" / "seeds" / "concepts.json"


def test_concepts_file_valid_json():
    with open(CONCEPTS_PATH) as f:
        data = json.load(f)
    assert isinstance(data, dict)
    assert len(data) >= 5


def test_concepts_have_required_fields():
    with open(CONCEPTS_PATH) as f:
        data = json.load(f)
    for name, concept in data.items():
        assert "description" in concept, f"{name} missing description"
        assert "mt_terms" in concept, f"{name} missing mt_terms"
        assert "lxx_terms" in concept, f"{name} missing lxx_terms"
        assert all(t.startswith("H") for t in concept["mt_terms"] if "+" not in t), f"{name} has non-H MT term"
        assert all(t.startswith("G") for t in concept["lxx_terms"] if "+" not in t), f"{name} has non-G LXX term"


def test_concepts_compound_terms():
    """Compound terms like H1121+H430 should contain + separator."""
    with open(CONCEPTS_PATH) as f:
        data = json.load(f)
    # divine_beings should have compound terms
    db = data["divine_beings"]
    compound_mt = [t for t in db["mt_terms"] if "+" in t]
    assert len(compound_mt) >= 1, "divine_beings should have at least one compound MT term"


def test_concepts_all_expected_present():
    """All 5 concepts from the spec should be present."""
    with open(CONCEPTS_PATH) as f:
        data = json.load(f)
    expected = ["divine_beings", "nephilim_giants", "covenant", "atonement_sacrifice", "spirit_wind"]
    for name in expected:
        assert name in data, f"Missing concept: {name}"
