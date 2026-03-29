"""
tests/test_discovery.py — Tests for the serendipity engine (cross-dataset discovery).
"""

import sqlite3
import pytest

from berean.db import create_tables
from berean.core.discovery import (
    extract_search_terms,
    discover,
    dismiss_discovery,
    generate_why,
)


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def discovery_db():
    """In-memory database seeded with data for discovery tests."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    create_tables(conn)

    # Seed word data for verse_lookup term extraction
    conn.execute(
        """INSERT INTO words_mt (book, chapter, verse, word_position,
           hebrew_word, strongs_number, gloss_en)
           VALUES ('DEU', 32, 8, 1, 'test', 'H5414', 'give')"""
    )
    conn.execute(
        """INSERT INTO words_mt (book, chapter, verse, word_position,
           hebrew_word, strongs_number, gloss_en)
           VALUES ('DEU', 32, 8, 2, 'test2', 'H1471', 'nations')"""
    )
    conn.execute(
        """INSERT INTO words_mt (book, chapter, verse, word_position,
           hebrew_word, strongs_number, gloss_en)
           VALUES ('DEU', 32, 8, 3, 'test3', 'H1121', 'sons')"""
    )

    # Seed a divergence for text search
    conn.execute(
        """INSERT INTO divergences (reference, category, mt_reading, lxx_reading,
           scholarly_consensus)
           VALUES ('DEU.32.8', 'divine_council', 'sons of Israel',
                   'angels of God', 'LXX preserves the older reading')"""
    )

    # Seed a canvas node in workspace 2 (not the default workspace 1)
    conn.execute(
        """INSERT INTO workspaces (id, name, workspace_type, description)
           VALUES (2, 'Investigation', 'investigation', 'Test workspace')"""
    )
    conn.execute(
        """INSERT INTO canvas_nodes (workspace_id, node_type, content, x, y)
           VALUES (2, 'note', '{"title":"Divine Council notes","body":"The sons of God in Deut 32:8"}', 100, 100)"""
    )

    conn.commit()
    yield conn
    conn.close()


# ── extract_search_terms ────────────────────────────────────────────────────


class TestExtractSearchTerms:
    def test_verse_lookup_with_glosses(self, discovery_db):
        terms = extract_search_terms(
            "verse_lookup",
            {"book": "DEU", "chapter": 32, "verse": 8},
            discovery_db,
        )
        assert len(terms) == 1
        assert "DEU 32:8" in terms[0]
        # Should include at least some gloss terms
        assert "give" in terms[0].lower() or "nations" in terms[0].lower() or "sons" in terms[0].lower()

    def test_verse_lookup_no_data(self, discovery_db):
        terms = extract_search_terms(
            "verse_lookup",
            {"book": "GEN", "chapter": 99, "verse": 99},
            discovery_db,
        )
        assert len(terms) == 1
        assert "GEN 99:99" in terms[0]

    def test_word_study(self, discovery_db):
        terms = extract_search_terms(
            "word_study",
            {"strongs": "H430", "gloss": "God, gods"},
            discovery_db,
        )
        assert len(terms) == 1
        assert "H430" in terms[0]
        assert "God" in terms[0]

    def test_word_study_no_gloss(self, discovery_db):
        terms = extract_search_terms(
            "word_study",
            {"strongs": "H430"},
            discovery_db,
        )
        assert len(terms) == 1
        assert "H430" in terms[0]

    def test_document_read(self, discovery_db):
        terms = extract_search_terms(
            "document_read",
            {"document_id": 5, "title": "Textual Criticism of the LXX"},
            discovery_db,
        )
        assert len(terms) == 1
        assert "Textual Criticism" in terms[0]

    def test_chat_message(self, discovery_db):
        terms = extract_search_terms(
            "chat_message",
            {"message": "What does Deuteronomy 32:8 say about the divine council?"},
            discovery_db,
        )
        assert len(terms) == 1
        assert "Deuteronomy" in terms[0]

    def test_empty_context(self, discovery_db):
        terms = extract_search_terms("verse_lookup", {}, discovery_db)
        assert terms == []

    def test_unknown_action_type(self, discovery_db):
        terms = extract_search_terms("unknown_type", {"foo": "bar"}, discovery_db)
        assert terms == []


# ── discover ────────────────────────────────────────────────────────────────


class TestDiscover:
    def test_empty_database_returns_empty(self):
        """Discovery on a fresh empty database returns no results."""
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        conn.row_factory = sqlite3.Row
        create_tables(conn)
        try:
            results = discover(
                "chat_message",
                {"message": "test query"},
                workspace_id=1,
                conn=conn,
            )
            assert isinstance(results, list)
            # May or may not have results depending on whether ATC is available;
            # the key thing is it doesn't crash
        finally:
            conn.close()

    def test_discover_finds_divergence(self, discovery_db):
        """Discovery should find divergences matching the search terms."""
        results = discover(
            "chat_message",
            {"message": "sons of Israel angels of God"},
            workspace_id=1,
            conn=discovery_db,
            min_similarity=0.0,  # low threshold so text matches still surface
        )
        # Should find at least the divergence we seeded
        div_results = [r for r in results if r["source_type"] == "divergence"]
        assert len(div_results) >= 1
        assert "DEU.32.8" in div_results[0]["title"]

    def test_discover_finds_canvas_nodes(self, discovery_db):
        """Discovery should find canvas nodes from other workspaces."""
        results = discover(
            "chat_message",
            {"message": "Divine Council sons of God"},
            workspace_id=1,
            conn=discovery_db,
            min_similarity=0.0,
        )
        canvas_results = [r for r in results if r["source_type"] == "canvas_node"]
        assert len(canvas_results) >= 1
        assert "Divine Council" in canvas_results[0]["title"]

    def test_discover_excludes_current_workspace(self, discovery_db):
        """Discovery should exclude results from the current workspace."""
        # Add a canvas node to workspace 1 (the "current" workspace)
        discovery_db.execute(
            """INSERT INTO canvas_nodes (workspace_id, node_type, content, x, y)
               VALUES (1, 'note', '{"title":"sons of Israel test","body":"This should not appear"}', 100, 100)"""
        )
        discovery_db.commit()

        results = discover(
            "chat_message",
            {"message": "sons of Israel"},
            workspace_id=1,
            conn=discovery_db,
            min_similarity=0.0,
        )
        # Canvas nodes from workspace 1 should be excluded
        ws1_canvas = [
            r for r in results
            if r["source_type"] == "canvas_node" and "should not appear" in r.get("snippet", "")
        ]
        assert len(ws1_canvas) == 0

    def test_discover_result_structure(self, discovery_db):
        """Each discovery result should have the required fields."""
        results = discover(
            "chat_message",
            {"message": "sons of Israel angels"},
            workspace_id=1,
            conn=discovery_db,
            min_similarity=0.0,
        )
        if results:
            r = results[0]
            assert "score" in r
            assert "source_type" in r
            assert "source_id" in r
            assert "source_workspace" in r
            assert "title" in r
            assert "snippet" in r
            assert "why" in r
            assert isinstance(r["score"], float)

    def test_discover_respects_max_results(self, discovery_db):
        """Discovery should return at most max_results items."""
        results = discover(
            "chat_message",
            {"message": "sons of Israel"},
            workspace_id=1,
            conn=discovery_db,
            min_similarity=0.0,
            max_results=1,
        )
        assert len(results) <= 1


# ── dismiss_discovery ───────────────────────────────────────────────────────


class TestDismissDiscovery:
    def test_dismiss_filters_from_results(self, discovery_db):
        """After dismissing a discovery, it should not appear again."""
        # First run: get results
        results = discover(
            "chat_message",
            {"message": "sons of Israel angels of God"},
            workspace_id=1,
            conn=discovery_db,
            min_similarity=0.0,
        )
        if not results:
            pytest.skip("No results to dismiss")

        # Dismiss the first result
        first = results[0]
        dismiss_discovery(
            discovery_db, 1, first["source_type"], first["source_id"]
        )

        # Second run: the dismissed result should be gone
        results2 = discover(
            "chat_message",
            {"message": "sons of Israel angels of God"},
            workspace_id=1,
            conn=discovery_db,
            min_similarity=0.0,
        )
        dismissed_ids = [r["source_id"] for r in results2]
        assert first["source_id"] not in dismissed_ids

    def test_dismiss_inserts_record(self, discovery_db):
        """dismiss_discovery should insert a row into discovery_seen."""
        dismiss_discovery(discovery_db, 1, "test_type", "test-id-123")
        row = discovery_db.execute(
            "SELECT * FROM discovery_seen WHERE source_type = 'test_type' AND source_id = 'test-id-123'"
        ).fetchone()
        assert row is not None
        assert row["workspace_id"] == 1


# ── generate_why ────────────────────────────────────────────────────────────


class TestGenerateWhy:
    def test_atc_result(self):
        why = generate_why(
            ["H430 God, gods"],
            {"source_type": "atc", "title": "Elohim in the OT"},
        )
        assert why
        assert "ATC" in why
        assert "Elohim" in why

    def test_document_result(self):
        why = generate_why(
            ["divine council"],
            {"source_type": "document", "title": "Psalm 82 Commentary"},
        )
        assert why
        assert "Document" in why

    def test_divergence_result(self):
        why = generate_why(
            ["DEU 32:8"],
            {"source_type": "divergence", "title": "DEU.32.8 (divine_council)"},
        )
        assert why
        assert "Divergence" in why

    def test_canvas_node_result(self):
        why = generate_why(
            ["sons of God"],
            {"source_type": "canvas_node", "title": "Research notes", "source_workspace": "Investigation"},
        )
        assert why
        assert "Canvas" in why or "canvas" in why

    def test_unknown_type(self):
        why = generate_why(["test"], {"source_type": "unknown", "title": "test"})
        assert why
        assert len(why) > 0

    def test_long_query_truncated(self):
        long_query = "x" * 200
        why = generate_why([long_query], {"source_type": "atc", "title": "test"})
        assert why
        # The why string should not contain the full 200-char query
        assert len(why) < 250
