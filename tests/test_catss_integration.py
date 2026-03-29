"""Integration test for CATSS ingestion against real .par files.

Run with: pytest tests/test_catss_integration.py -v -m integration
Requires: CATSS data cloned to data/sources/catss/
"""
import pytest
from pathlib import Path

pytestmark = pytest.mark.integration

CATSS_DIR = Path(__file__).parent.parent / "data" / "sources" / "catss" / "data" / "catss" / "parallel_hebrew_greek"


@pytest.fixture
def real_catss_entries():
    if not CATSS_DIR.exists():
        pytest.skip("CATSS data not available")
    from berean.ingest.catss import parse_all_par_files
    entries, skipped = parse_all_par_files(CATSS_DIR)
    return entries, skipped


def test_catss_parses_all_books(real_catss_entries):
    entries, skipped = real_catss_entries
    books = set(e["book"] for e in entries)
    assert "GEN" in books
    assert "DEU" in books
    assert "PSA" in books
    assert "ISA" in books
    assert len(books) >= 30


def test_catss_reports_skipped_books(real_catss_entries):
    entries, skipped = real_catss_entries
    assert isinstance(skipped, list)


def test_catss_entry_count(real_catss_entries):
    entries, _ = real_catss_entries
    assert len(entries) > 100000


def test_catss_gen_1_1(real_catss_entries):
    entries, _ = real_catss_entries
    gen_1_1 = [e for e in entries if e["book"] == "GEN" and e["chapter"] == 1 and e["verse"] == 1]
    assert len(gen_1_1) >= 5


def test_catss_deut_32_8(real_catss_entries):
    entries, _ = real_catss_entries
    d328 = [e for e in entries if e["book"] == "DEU" and e["chapter"] == 32 and e["verse"] == 8]
    assert len(d328) > 0
    for entry in d328:
        assert entry["hebrew_word"], f"Empty Hebrew in DEU 32:8 pos {entry['word_position']}"
        assert entry["greek_word"], f"Empty Greek in DEU 32:8 pos {entry['word_position']}"


def test_catss_no_a_variants(real_catss_entries):
    entries, _ = real_catss_entries
    for e in entries:
        assert e["book"] not in ("JOSHA", "JDGA"), f"A-variant book found: {e['book']}"


def test_catss_hebrew_is_unicode(real_catss_entries):
    """All Hebrew words should be Unicode, not ASCII Betacode."""
    entries, _ = real_catss_entries
    sample = entries[:1000]
    for e in sample:
        hw = e["hebrew_word"]
        if hw and hw not in ("---", "--+", "^^^"):
            has_hebrew = any(0x0590 <= ord(c) <= 0x05FF for c in hw)
            assert has_hebrew, f"Non-Unicode Hebrew: {hw} at {e['book']} {e['chapter']}:{e['verse']}"


def test_catss_greek_is_unicode(real_catss_entries):
    """All Greek words should be Unicode, not ASCII Betacode."""
    entries, _ = real_catss_entries
    sample = entries[:1000]
    for e in sample:
        gw = e["greek_word"]
        if gw and gw.strip() and gw not in ("---", "--+", "^^^"):
            has_greek = any(0x0370 <= ord(c) <= 0x03FF or 0x1F00 <= ord(c) <= 0x1FFF for c in gw)
            assert has_greek, f"Non-Unicode Greek: {gw} at {e['book']} {e['chapter']}:{e['verse']}"
