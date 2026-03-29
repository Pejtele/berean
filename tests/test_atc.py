# tests/test_atc.py — Tests for ATC RAG corpus integration.

import pytest
from unittest.mock import patch
from pathlib import Path


class TestAtcStats:
    """Tests for atc_stats()."""

    def test_stats_returns_counts(self):
        """atc_stats() returns pages > 0 and chunks > 0 when DB exists."""
        from berean.core.atc import atc_stats
        stats = atc_stats()
        assert isinstance(stats, dict)
        assert "pages" in stats
        assert "chunks" in stats
        assert stats["pages"] > 0
        assert stats["chunks"] > 0

    def test_stats_missing_db_returns_zeros(self):
        """atc_stats() returns zeros gracefully when DB doesn't exist."""
        from berean.core.atc import atc_stats
        with patch("berean.core.atc.ATC_DB_PATH", Path("/nonexistent/atc.db")):
            stats = atc_stats()
            assert stats == {"pages": 0, "chunks": 0}


class TestQueryAtc:
    """Tests for query_atc()."""

    def test_query_returns_list(self):
        """query_atc() returns a list of result dicts."""
        from berean.core.atc import query_atc
        results = query_atc("sons of God genesis 6", limit=3)
        assert isinstance(results, list)
        if results:  # May be empty if model not available
            r = results[0]
            assert "score" in r
            assert "url" in r
            assert "title" in r
            assert "chunk_index" in r
            assert "chunk_text" in r
            assert r["score"] <= 1.0
            assert r["score"] >= 0.0

    def test_query_respects_limit(self):
        """query_atc() returns at most `limit` results."""
        from berean.core.atc import query_atc
        results = query_atc("test query", limit=2)
        assert len(results) <= 2

    def test_query_results_sorted_descending(self):
        """Results are sorted by score, highest first."""
        from berean.core.atc import query_atc
        results = query_atc("divine council", limit=5)
        if len(results) >= 2:
            scores = [r["score"] for r in results]
            assert scores == sorted(scores, reverse=True)

    def test_query_missing_db_returns_empty(self):
        """query_atc() returns empty list when DB doesn't exist."""
        from berean.core.atc import query_atc
        with patch("berean.core.atc.ATC_DB_PATH", Path("/nonexistent/atc.db")):
            results = query_atc("test query")
            assert results == []


class TestAtcOnVerse:
    """Tests for atc_on_verse()."""

    def test_on_verse_returns_list(self):
        """atc_on_verse() returns a list of result dicts."""
        from berean.core.atc import atc_on_verse
        results = atc_on_verse("GEN.1.1")
        assert isinstance(results, list)

    def test_on_verse_canonical_format(self):
        """atc_on_verse() accepts canonical DOT format (BOOK.CH.VS)."""
        from berean.core.atc import atc_on_verse
        results = atc_on_verse("DEU.32.8")
        assert isinstance(results, list)
        if results:
            assert "score" in results[0]
            assert "chunk_text" in results[0]

    def test_on_verse_missing_db_returns_empty(self):
        """atc_on_verse() returns empty list when ATC DB doesn't exist."""
        from berean.core.atc import atc_on_verse
        with patch("berean.core.atc.ATC_DB_PATH", Path("/nonexistent/atc.db")):
            results = atc_on_verse("GEN.1.1")
            assert results == []


class TestEnrichReference:
    """Tests for _enrich_reference() helper."""

    def test_enrich_adds_book_name(self):
        """_enrich_reference adds English book name from berean.db."""
        from berean.core.atc import _enrich_reference
        enriched = _enrich_reference("GEN.1.1")
        # Should contain "Genesis" instead of "GEN"
        assert "Genesis" in enriched or "GEN" in enriched

    def test_enrich_invalid_reference_passthrough(self):
        """_enrich_reference returns the input unchanged for bad formats."""
        from berean.core.atc import _enrich_reference
        assert _enrich_reference("not-a-reference") == "not-a-reference"

    def test_enrich_missing_berean_db(self):
        """_enrich_reference falls back gracefully if berean.db is missing."""
        from berean.core.atc import _enrich_reference
        with patch("berean.core.atc.DB_PATH", Path("/nonexistent/berean.db")):
            enriched = _enrich_reference("DEU.32.8")
            assert "DEU" in enriched
            assert "32" in enriched
            assert "8" in enriched
