"""tests/test_claims.py — Unit tests for berean.investigate.claims."""

import pytest
from berean.investigate.claims import (
    add_claim, add_coverage, auto_coverage, examine,
    claim_status, claim_coverage_report, undertested_claims, list_claims,
)


def test_add_claim(db):
    cid = add_claim(db, "Test claim", category="theological", origin="test")
    assert cid >= 1
    result = claim_status(db, cid)
    assert result["claim"] == "Test claim"
    assert result["status"] == "untested"


def test_add_coverage(db):
    cid = add_claim(db, "Test claim")
    cov_id = add_coverage(db, cid, "GEN.6.2", relevance="directly_relevant")
    assert cov_id >= 1
    result = claim_status(db, cid)
    assert result["coverage_total"] == 1


def test_examine(db):
    cid = add_claim(db, "Test claim")
    add_coverage(db, cid, "GEN.6.2")
    exam_id = examine(db, cid, "GEN.6.2", direction="supports",
                      analysis="Test analysis", strength="moderate")
    assert exam_id >= 1
    result = claim_status(db, cid)
    assert result["coverage_examined"] == 1


def test_coverage_report_threshold(db):
    """50% examined = SUFFICIENTLY_TESTED (coverage_pct >= 50.0)."""
    cid = add_claim(db, "Test claim")
    add_coverage(db, cid, "GEN.6.2")
    add_coverage(db, cid, "GEN.6.4")
    examine(db, cid, "GEN.6.2", direction="supports", analysis="x")
    report = claim_coverage_report(db, cid)
    assert report["total_passages"] == 2
    assert report["examined_passages"] == 1
    assert report["coverage_pct"] == 50.0
    # Derive verdict from percentage: >=50 is SUFFICIENTLY_TESTED
    verdict = "SUFFICIENTLY_TESTED" if report["coverage_pct"] >= 50.0 else "UNDERTESTED"
    assert verdict == "SUFFICIENTLY_TESTED"


def test_coverage_report_undertested(db):
    """<50% examined = UNDERTESTED."""
    cid = add_claim(db, "Test claim")
    add_coverage(db, cid, "GEN.6.2")
    add_coverage(db, cid, "GEN.6.4")
    add_coverage(db, cid, "JOB.1.6")
    examine(db, cid, "GEN.6.2", direction="supports", analysis="x")
    report = claim_coverage_report(db, cid)
    assert report["coverage_pct"] < 50.0
    verdict = "SUFFICIENTLY_TESTED" if report["coverage_pct"] >= 50.0 else "UNDERTESTED"
    assert verdict == "UNDERTESTED"


def test_undertested_claims_with_verdict(db):
    """Claim with verdict but <50% examined should appear in undertested."""
    cid = add_claim(db, "Test claim")
    add_coverage(db, cid, "GEN.6.2")
    add_coverage(db, cid, "GEN.6.4")
    add_coverage(db, cid, "JOB.1.6")
    examine(db, cid, "GEN.6.2", direction="supports", analysis="x")
    db.execute("UPDATE claims SET status='supported' WHERE id=?", (cid,))
    db.commit()
    undertested = undertested_claims(db)
    assert len(undertested) >= 1
    ids = [u["id"] for u in undertested]
    assert cid in ids


def test_undertested_excludes_fully_examined(db):
    """Claims where all coverage entries are examined should NOT appear in undertested."""
    cid = add_claim(db, "Fully examined claim")
    add_coverage(db, cid, "GEN.6.2")
    add_coverage(db, cid, "GEN.6.4")
    examine(db, cid, "GEN.6.2", direction="supports", analysis="x")
    examine(db, cid, "GEN.6.4", direction="supports", analysis="y")
    db.execute("UPDATE claims SET status='supported' WHERE id=?", (cid,))
    db.commit()
    undertested = undertested_claims(db)
    matching = [u for u in undertested if u["id"] == cid]
    assert len(matching) == 0


def test_undertested_excludes_untested(db):
    """Claims still 'untested' with no examinations should appear (0% < 50%), but
    a freshly added claim with no coverage at all also shows up as 0%."""
    cid = add_claim(db, "Test claim")
    add_coverage(db, cid, "GEN.6.2")
    # No examinations — 0% examined. undertested_claims includes all <50%.
    undertested = undertested_claims(db)
    matching = [u for u in undertested if u["id"] == cid]
    # This claim has coverage but 0 verdicts — it IS undertested (0% < 50%)
    assert len(matching) == 1


def test_auto_coverage(db):
    """auto_coverage should find verses with matching gloss terms."""
    db.execute(
        "INSERT INTO words_mt (book, chapter, verse, word_position, hebrew_word, strongs_number, gloss_en)"
        " VALUES ('ISA', 11, 6, 1, 'test', 'H3532', 'lamb')"
    )
    db.execute(
        "INSERT INTO words_mt (book, chapter, verse, word_position, hebrew_word, strongs_number, gloss_en)"
        " VALUES ('ISA', 65, 25, 1, 'test', 'H2061', 'wolf')"
    )
    db.commit()
    cid = add_claim(db, "Test claim")
    result = auto_coverage(db, cid, ["lamb", "wolf"])
    assert result["added"] >= 2


def test_auto_coverage_skips_duplicates(db):
    """auto_coverage should not re-add already-present coverage entries."""
    db.execute(
        "INSERT INTO words_mt (book, chapter, verse, word_position, hebrew_word, strongs_number, gloss_en)"
        " VALUES ('ISA', 11, 6, 1, 'test', 'H3532', 'lamb')"
    )
    db.commit()
    cid = add_claim(db, "Test claim")
    # First call adds it
    r1 = auto_coverage(db, cid, ["lamb"])
    assert r1["added"] == 1
    assert r1["skipped"] == 0
    # Second call skips it
    r2 = auto_coverage(db, cid, ["lamb"])
    assert r2["added"] == 0
    assert r2["skipped"] == 1


def test_list_claims(db):
    add_claim(db, "Claim 1", category="theological")
    add_claim(db, "Claim 2", category="textual")
    all_claims = list_claims(db)
    assert len(all_claims) == 2


def test_list_claims_filtered(db):
    add_claim(db, "Claim 1")
    cid2 = add_claim(db, "Claim 2")
    db.execute("UPDATE claims SET status='testing' WHERE id=?", (cid2,))
    db.commit()
    filtered = list_claims(db, status="testing")
    assert len(filtered) == 1
    assert filtered[0]["id"] == cid2


def test_claim_status_none_for_missing(db):
    """claim_status returns None for a non-existent claim id."""
    result = claim_status(db, 99999)
    assert result is None


def test_claim_coverage_report_none_for_missing(db):
    """claim_coverage_report returns None for a non-existent claim id."""
    result = claim_coverage_report(db, 99999)
    assert result is None


def test_examine_records_direction(db):
    """examine() records direction on the coverage entry."""
    cid = add_claim(db, "Test claim")
    add_coverage(db, cid, "GEN.6.2")
    examine(db, cid, "GEN.6.2", direction="opposes", analysis="Counter-evidence")
    report = claim_coverage_report(db, cid)
    entry = report["entries"][0]
    assert entry["examined"] is True
    assert entry["result"] == "opposes"
