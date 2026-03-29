"""
tests/test_chat.py — Tests for the LLM chat module.

Tests cover:
  - Reference extraction from natural language queries
  - Context building with Berean data
  - System prompt formatting
  - Citation parsing from LLM responses
  - Chat API endpoints (with mocked LLM client)
"""

import json
import pytest
from unittest.mock import patch, MagicMock

from berean.core.chat import (
    extract_references,
    build_context,
    format_system_prompt,
    parse_citations,
)


# ── Reference extraction tests ───────────────────────────────────────────────

class TestExtractReferences:
    """Test extract_references() regex patterns."""

    def test_standard_reference(self):
        refs = extract_references("What does Genesis 1:1 mean?")
        assert "Genesis 1:1" in refs

    def test_abbreviated_reference(self):
        refs = extract_references("Look at Deut 32:8 and its implications")
        assert "Deut 32:8" in refs

    def test_canonical_dot_format(self):
        refs = extract_references("Compare DEU.32.8 with PSA.82.1")
        assert "DEU.32.8" in refs
        assert "PSA.82.1" in refs

    def test_verse_range(self):
        refs = extract_references("Read Genesis 1:1-3")
        assert "Genesis 1:1-3" in refs

    def test_multiple_references(self):
        refs = extract_references(
            "Compare Deuteronomy 32:8 with Psalm 82:1 and Genesis 6:2"
        )
        assert len(refs) >= 3

    def test_numbered_book(self):
        refs = extract_references("What about 1 Samuel 17:4?")
        assert any("Samuel 17:4" in r for r in refs)

    def test_no_references(self):
        refs = extract_references("What is the divine council?")
        assert refs == []

    def test_empty_string(self):
        refs = extract_references("")
        assert refs == []

    def test_dedup(self):
        refs = extract_references("Genesis 1:1 is like Genesis 1:1")
        assert len(refs) == 1


# ── Context building tests ────────────────────────────────────────────────────

class TestBuildContext:
    """Test build_context() gathers data from Berean modules."""

    def test_context_with_known_verse(self, db):
        """Context building with a verse that exists in the test DB."""
        # Seed data
        db.execute(
            "INSERT INTO book_names (book_id, name_en, abbrev_en, total_chapters) "
            "VALUES ('GEN', 'Genesis', 'Gen', 50)"
        )
        db.execute(
            "INSERT INTO verses_mt (book, chapter, verse, hebrew_text) "
            "VALUES ('GEN', 1, 1, 'test hebrew')"
        )
        db.commit()

        context = build_context("What does Genesis 1:1 mean?", db)
        assert "references_found" in context
        assert "Genesis 1:1" in context["references_found"]
        assert isinstance(context["verses"], list)
        assert isinstance(context["atc_results"], list)
        assert isinstance(context["doc_results"], list)

    def test_context_with_no_references(self, db):
        """Context building when no verse references are in the query."""
        context = build_context("What is the divine council?", db)
        assert context["references_found"] == []
        assert context["verses"] == []

    def test_context_handles_bad_reference(self, db):
        """Context building with an invalid reference doesn't crash."""
        context = build_context("Look at ZZZZZ 99:99", db)
        # Should have an error for the failed lookup but not crash
        assert isinstance(context["errors"], list)


# ── System prompt formatting tests ────────────────────────────────────────────

class TestFormatSystemPrompt:
    """Test format_system_prompt() output."""

    def test_empty_context(self):
        context = {
            "references_found": [],
            "verses": [],
            "atc_results": [],
            "doc_results": [],
            "errors": [],
        }
        prompt = format_system_prompt(context)
        assert "biblical research assistant" in prompt
        assert "[verse:BOOK.CH.VS]" in prompt

    def test_with_verse_data(self):
        context = {
            "references_found": ["DEU.32.8"],
            "verses": [{
                "reference": {"book": "DEU", "book_name": "Deuteronomy", "chapter": 32, "verse": 8},
                "mt": {
                    "hebrew": "test hebrew",
                    "transliteration": "test translit",
                    "words": [
                        {"hebrew": "word", "strongs": "H5157", "gloss": "to inherit"}
                    ],
                },
                "lxx": {
                    "greek": "test greek",
                    "transliteration": None,
                    "confidence": "certain",
                    "words": [],
                },
                "translations": [
                    {"id": "KJV", "language": "en", "text": "When the most High divided..."},
                ],
                "divergence": {
                    "category": "divine_council",
                    "mt_reading": "sons of Israel",
                    "lxx_reading": "angels of God",
                    "scholarly_consensus": "LXX original",
                    "dss_witness": None,
                    "nt_citation": None,
                    "nt_follows": None,
                },
            }],
            "atc_results": [],
            "doc_results": [],
            "errors": [],
        }
        prompt = format_system_prompt(context)
        assert "Deuteronomy 32:8" in prompt
        assert "test hebrew" in prompt
        assert "divine_council" in prompt
        assert "sons of Israel" in prompt

    def test_with_atc_results(self):
        context = {
            "references_found": [],
            "verses": [],
            "atc_results": [{
                "title": "Test Article",
                "url": "https://example.com/test",
                "score": 0.85,
                "chunk_text": "This is a test chunk about theology.",
            }],
            "doc_results": [],
            "errors": [],
        }
        prompt = format_system_prompt(context)
        assert "ATC CORPUS" in prompt
        assert "Test Article" in prompt

    def test_with_doc_results(self):
        context = {
            "references_found": [],
            "verses": [],
            "atc_results": [],
            "doc_results": [{
                "document_id": 1,
                "title": "My Research",
                "score": 0.9,
                "chunk_text": "Some research content.",
            }],
            "errors": [],
        }
        prompt = format_system_prompt(context)
        assert "UPLOADED DOCUMENT" in prompt
        assert "My Research" in prompt


# ── Citation parsing tests ────────────────────────────────────────────────────

class TestParseCitations:
    """Test parse_citations() regex extraction."""

    def test_verse_citation(self):
        text = "As we see in [verse:DEU.32.8], the text reads..."
        citations = parse_citations(text)
        assert len(citations) == 1
        assert citations[0]["type"] == "verse"
        assert citations[0]["value"] == "DEU.32.8"

    def test_word_citation_hebrew(self):
        text = "The word [word:H430] (elohim) appears here."
        citations = parse_citations(text)
        assert len(citations) == 1
        assert citations[0]["type"] == "word"
        assert citations[0]["value"] == "H430"

    def test_word_citation_greek(self):
        text = "The Greek [word:G2316] (theos) is used."
        citations = parse_citations(text)
        assert len(citations) == 1
        assert citations[0]["type"] == "word"
        assert citations[0]["value"] == "G2316"

    def test_divergence_citation(self):
        text = "There is a known [divergence:DEU.32.8] here."
        citations = parse_citations(text)
        assert len(citations) == 1
        assert citations[0]["type"] == "divergence"
        assert citations[0]["value"] == "DEU.32.8"

    def test_doc_citation(self):
        text = "According to [doc:5], the evidence shows..."
        citations = parse_citations(text)
        assert len(citations) == 1
        assert citations[0]["type"] == "doc"
        assert citations[0]["value"] == "5"

    def test_atc_citation(self):
        text = "Darwin discusses this in [atc:https://example.com/article]."
        citations = parse_citations(text)
        assert len(citations) == 1
        assert citations[0]["type"] == "atc"
        assert citations[0]["value"] == "https://example.com/article"

    def test_multiple_citations(self):
        text = (
            "In [verse:DEU.32.8], the word [word:H1121] means 'sons'. "
            "This relates to [divergence:DEU.32.8] which shows a key difference."
        )
        citations = parse_citations(text)
        assert len(citations) == 3
        types = {c["type"] for c in citations}
        assert types == {"verse", "word", "divergence"}

    def test_no_citations(self):
        text = "This is a plain response with no citation markers."
        citations = parse_citations(text)
        assert citations == []


# ── API endpoint tests ────────────────────────────────────────────────────────

class TestChatAPI:
    """Test chat API endpoints."""

    def test_chat_status_endpoint(self, client_with_data):
        """The /api/chat/status endpoint returns LLM availability info."""
        resp = client_with_data.get("/api/chat/status")
        assert resp.status_code == 200
        data = resp.json()
        assert "available" in data
        assert "provider" in data
        assert "model" in data

    def test_chat_history_empty(self, client_with_data):
        """Empty history returns an empty list."""
        resp = client_with_data.get("/api/chat/history?workspace_id=1")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_chat_post_and_history(self, client_with_data):
        """Posting a chat message saves it and the response to history."""
        # Mock the LLM client so we don't need a real one
        mock_result = {
            "response": "This is a test response about [verse:DEU.32.8].",
            "context": {
                "references_found": ["DEU.32.8"],
                "atc_results": [],
                "doc_results": [],
            },
            "error": None,
        }
        with patch("berean.api.server.chat_fn", return_value=mock_result):
            resp = client_with_data.post(
                "/api/chat",
                json={"message": "What does Deut 32:8 say?", "workspace_id": 1},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["response"] is not None
            assert len(data["citations"]) >= 1

        # Check history has both user and assistant messages
        resp = client_with_data.get("/api/chat/history?workspace_id=1")
        assert resp.status_code == 200
        messages = resp.json()
        assert len(messages) == 2
        assert messages[0]["role"] == "user"
        assert messages[1]["role"] == "assistant"

    def test_clear_chat_history(self, client_with_data):
        """Clearing history removes all messages for a workspace."""
        # First add a message via direct DB insert (simpler than mocking LLM)
        import sqlite3
        from berean.api.server import app, get_db_conn

        # Get the overridden connection
        gen = app.dependency_overrides[get_db_conn]()
        conn = next(gen)
        conn.execute(
            "INSERT INTO chat_messages (workspace_id, role, content) VALUES (1, 'user', 'test')"
        )
        conn.commit()

        # Verify it's there
        resp = client_with_data.get("/api/chat/history?workspace_id=1")
        assert len(resp.json()) == 1

        # Clear
        resp = client_with_data.delete("/api/chat/history?workspace_id=1")
        assert resp.status_code == 200
        assert resp.json()["cleared"] is True

        # Verify empty
        resp = client_with_data.get("/api/chat/history?workspace_id=1")
        assert resp.json() == []

    def test_chat_llm_error_returns_context(self, client_with_data):
        """When LLM fails, the API still returns context summary."""
        mock_result = {
            "response": None,
            "context": {
                "references_found": ["Deut 32:8"],
                "atc_results": [],
                "doc_results": [],
            },
            "error": "Connection refused",
        }
        with patch("berean.api.server.chat_fn", return_value=mock_result):
            resp = client_with_data.post(
                "/api/chat",
                json={"message": "Tell me about Deut 32:8", "workspace_id": 1},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["response"] is None
            assert data["error"] == "Connection refused"
            assert "context_summary" in data
