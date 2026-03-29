# tests/test_documents.py — Tests for document upload, chunking, and search.

import sqlite3
import pytest
from pathlib import Path

from berean.db import create_tables
from berean.core.documents import (
    upload_document,
    search_documents,
    list_documents,
    get_document,
    delete_document,
    document_stats,
    _chunk_text,
    _split_sentences,
    _strip_html,
)


@pytest.fixture
def doc_db(tmp_path):
    """In-memory SQLite DB with document tables."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # Enable foreign key support for CASCADE deletes
    conn.execute("PRAGMA foreign_keys = ON")
    create_tables(conn)
    yield conn
    conn.close()


@pytest.fixture
def sample_txt(tmp_path):
    """Create a sample .txt file for testing."""
    content = (
        "The divine council in Deuteronomy 32 includes the sons of God "
        "who were allotted to the nations. When the Most High divided the "
        "nations, He set the boundaries of the peoples according to the "
        "number of the sons of God. This is a key passage for understanding "
        "the heavenly court and the divine administration of nations in the "
        "ancient Near Eastern context."
    )
    path = tmp_path / "test_divine_council.txt"
    path.write_text(content, encoding="utf-8")
    return path


@pytest.fixture
def sample_html(tmp_path):
    """Create a sample .html file for testing."""
    content = """<html><body>
    <h1>Septuagint Studies</h1>
    <p>The Septuagint (LXX) is the Greek translation of the Hebrew Bible.</p>
    <p>It was translated in Alexandria, Egypt, beginning in the 3rd century BC.</p>
    </body></html>"""
    path = tmp_path / "test_lxx.html"
    path.write_text(content, encoding="utf-8")
    return path


@pytest.fixture
def sample_md(tmp_path):
    """Create a sample .md file for testing."""
    content = """# Dead Sea Scrolls and Textual Criticism

The Dead Sea Scrolls provide valuable witness to the text of the Hebrew Bible.
Fragments found at Qumran include portions of every Old Testament book except Esther.
The scrolls date from approximately 250 BC to 68 AD.

## Significance for MT-LXX Divergences

In several cases, the Dead Sea Scrolls agree with the LXX against the MT,
suggesting that the LXX translators had access to a Hebrew Vorlage that
differed from the proto-Masoretic text.
"""
    path = tmp_path / "test_dss.md"
    path.write_text(content, encoding="utf-8")
    return path


class TestChunking:
    """Tests for text chunking utilities."""

    def test_split_sentences_basic(self):
        text = "First sentence. Second sentence. Third sentence."
        sentences = _split_sentences(text)
        assert len(sentences) == 3
        assert sentences[0] == "First sentence."
        assert sentences[2] == "Third sentence."

    def test_chunk_text_small_text(self):
        """Small text produces a single chunk."""
        text = "This is a short text with just a few words."
        chunks = _chunk_text(text, chunk_size=512, overlap=50)
        assert len(chunks) == 1
        assert "short text" in chunks[0]

    def test_chunk_text_produces_overlap(self):
        """Chunks should overlap when text is large enough."""
        # Create text with many sentences, each 10 words
        sentences = [f"Sentence number {i} has several words in it here." for i in range(30)]
        text = " ".join(sentences)
        chunks = _chunk_text(text, chunk_size=80, overlap=20)
        assert len(chunks) >= 2

        # Check that second chunk contains some words from end of first chunk
        first_words = set(chunks[0].split()[-20:])
        second_words = set(chunks[1].split()[:20])
        # There should be overlap
        assert len(first_words & second_words) > 0

    def test_chunk_text_empty(self):
        """Empty text produces no chunks."""
        assert _chunk_text("") == []
        assert _chunk_text("   ") == []

    def test_strip_html(self):
        """HTML tags are stripped, text preserved."""
        html = "<h1>Title</h1><p>Paragraph <b>bold</b> text.</p>"
        text = _strip_html(html)
        assert "Title" in text
        assert "Paragraph" in text
        assert "bold" in text
        assert "<h1>" not in text
        assert "<p>" not in text


class TestUploadDocument:
    """Tests for upload_document()."""

    def test_upload_txt_file(self, doc_db, sample_txt):
        """Uploading a .txt file stores document and chunks."""
        doc_id = upload_document(doc_db, sample_txt, title="Divine Council Test")
        assert doc_id > 0

        # Document exists
        doc = get_document(doc_db, doc_id)
        assert doc is not None
        assert doc["title"] == "Divine Council Test"
        assert doc["doc_type"] == "txt"
        assert doc["source"] == "upload"
        assert "divine council" in doc["content_text"].lower()

        # Chunks were created
        assert doc["chunk_count"] > 0

    def test_upload_html_file(self, doc_db, sample_html):
        """Uploading an HTML file strips tags and creates chunks."""
        doc_id = upload_document(doc_db, sample_html, title="LXX Overview")
        doc = get_document(doc_db, doc_id)
        assert doc is not None
        assert doc["doc_type"] == "html"
        assert "Septuagint" in doc["content_text"]
        # HTML tags should not be in extracted text
        assert "<html>" not in doc["content_text"]

    def test_upload_md_file(self, doc_db, sample_md):
        """Uploading a markdown file works."""
        doc_id = upload_document(doc_db, sample_md)
        doc = get_document(doc_db, doc_id)
        assert doc is not None
        assert doc["doc_type"] == "md"
        assert "Dead Sea Scrolls" in doc["content_text"]

    def test_upload_auto_title(self, doc_db, sample_txt):
        """Title defaults to filename stem when not provided."""
        doc_id = upload_document(doc_db, sample_txt)
        doc = get_document(doc_db, doc_id)
        assert doc["title"] == "test_divine_council"

    def test_upload_empty_file_raises(self, doc_db, tmp_path):
        """Empty file raises ValueError."""
        empty = tmp_path / "empty.txt"
        empty.write_text("", encoding="utf-8")
        with pytest.raises(ValueError, match="No text could be extracted"):
            upload_document(doc_db, empty)


class TestSearchDocuments:
    """Tests for search_documents()."""

    def test_search_returns_results(self, doc_db, sample_txt):
        """Search finds relevant chunks after upload."""
        upload_document(doc_db, sample_txt, title="Divine Council")
        results = search_documents("sons of God nations", doc_db, limit=5)
        assert len(results) > 0
        assert results[0]["score"] > 0
        assert results[0]["title"] == "Divine Council"
        assert "chunk_text" in results[0]

    def test_search_empty_db(self, doc_db):
        """Search on empty DB returns empty list."""
        results = search_documents("test query", doc_db)
        assert results == []

    def test_search_respects_limit(self, doc_db, sample_txt, sample_md):
        """Search respects limit parameter."""
        upload_document(doc_db, sample_txt, title="Doc 1")
        upload_document(doc_db, sample_md, title="Doc 2")
        results = search_documents("scrolls", doc_db, limit=1)
        assert len(results) <= 1

    def test_search_results_sorted(self, doc_db, sample_txt, sample_md):
        """Search results are sorted by score descending."""
        upload_document(doc_db, sample_txt, title="Doc 1")
        upload_document(doc_db, sample_md, title="Doc 2")
        results = search_documents("divine council nations", doc_db, limit=10)
        if len(results) >= 2:
            scores = [r["score"] for r in results]
            assert scores == sorted(scores, reverse=True)


class TestListDocuments:
    """Tests for list_documents()."""

    def test_list_empty(self, doc_db):
        """Empty DB returns empty list."""
        assert list_documents(doc_db) == []

    def test_list_returns_uploaded_docs(self, doc_db, sample_txt, sample_md):
        """Lists all uploaded documents."""
        upload_document(doc_db, sample_txt, title="Doc A")
        upload_document(doc_db, sample_md, title="Doc B")
        docs = list_documents(doc_db)
        assert len(docs) == 2
        titles = {d["title"] for d in docs}
        assert "Doc A" in titles
        assert "Doc B" in titles


class TestDeleteDocument:
    """Tests for delete_document()."""

    def test_delete_removes_doc_and_chunks(self, doc_db, sample_txt):
        """Deleting a document removes both the document and its chunks."""
        doc_id = upload_document(doc_db, sample_txt, title="To Delete")

        # Verify chunks exist
        chunk_count = doc_db.execute(
            "SELECT COUNT(*) FROM document_chunks WHERE document_id = ?", (doc_id,)
        ).fetchone()[0]
        assert chunk_count > 0

        # Delete
        assert delete_document(doc_db, doc_id) is True

        # Document gone
        assert get_document(doc_db, doc_id) is None

        # Chunks gone
        chunk_count = doc_db.execute(
            "SELECT COUNT(*) FROM document_chunks WHERE document_id = ?", (doc_id,)
        ).fetchone()[0]
        assert chunk_count == 0

    def test_delete_nonexistent(self, doc_db):
        """Deleting a non-existent document returns False."""
        assert delete_document(doc_db, 999) is False


class TestDocumentStats:
    """Tests for document_stats()."""

    def test_stats_empty(self, doc_db):
        assert document_stats(doc_db) == {"documents": 0, "chunks": 0}

    def test_stats_after_upload(self, doc_db, sample_txt):
        upload_document(doc_db, sample_txt, title="Test")
        stats = document_stats(doc_db)
        assert stats["documents"] == 1
        assert stats["chunks"] > 0


class TestDocumentAPI:
    """Integration tests for document API endpoints."""

    @pytest.fixture
    def doc_client(self, tmp_path):
        """TestClient with document tables ready."""
        from fastapi.testclient import TestClient
        from berean.api.server import app, get_db_conn
        from berean.db import create_tables

        conn = sqlite3.connect(":memory:", check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        create_tables(conn)

        # Seed minimal book data for the other endpoints
        conn.execute("""INSERT INTO book_names (book_id,name_en,abbrev_en,total_chapters)
                      VALUES ('GEN','Genesis','Gen',50)""")
        conn.commit()

        def override_db():
            yield conn

        app.dependency_overrides[get_db_conn] = override_db
        client = TestClient(app)
        yield client
        app.dependency_overrides.clear()
        conn.close()

    def test_upload_endpoint(self, doc_client, tmp_path):
        """POST /api/documents/upload uploads and processes a file."""
        txt_file = tmp_path / "upload_test.txt"
        txt_file.write_text(
            "The Septuagint provides a Greek witness to the Old Testament text.",
            encoding="utf-8",
        )

        with open(txt_file, "rb") as f:
            resp = doc_client.post(
                "/api/documents/upload",
                files={"file": ("upload_test.txt", f, "text/plain")},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert "id" in data
        assert data["chunks"] > 0

    def test_list_endpoint(self, doc_client, tmp_path):
        """GET /api/documents lists uploaded docs."""
        # Upload a file first
        txt_file = tmp_path / "list_test.txt"
        txt_file.write_text("Test content for listing.", encoding="utf-8")
        with open(txt_file, "rb") as f:
            doc_client.post(
                "/api/documents/upload",
                files={"file": ("list_test.txt", f, "text/plain")},
            )

        resp = doc_client.get("/api/documents")
        assert resp.status_code == 200
        docs = resp.json()
        assert len(docs) >= 1

    def test_get_document_endpoint(self, doc_client, tmp_path):
        """GET /api/documents/{id} returns document detail."""
        txt_file = tmp_path / "get_test.txt"
        txt_file.write_text("Content for get test.", encoding="utf-8")
        with open(txt_file, "rb") as f:
            upload_resp = doc_client.post(
                "/api/documents/upload",
                files={"file": ("get_test.txt", f, "text/plain")},
            )
        doc_id = upload_resp.json()["id"]

        resp = doc_client.get(f"/api/documents/{doc_id}")
        assert resp.status_code == 200
        doc = resp.json()
        assert doc["title"] == "get_test"
        assert "content_text" in doc

    def test_get_document_404(self, doc_client):
        """GET /api/documents/{id} returns 404 for missing doc."""
        resp = doc_client.get("/api/documents/999")
        assert resp.status_code == 404

    def test_delete_endpoint(self, doc_client, tmp_path):
        """DELETE /api/documents/{id} removes the document."""
        txt_file = tmp_path / "delete_test.txt"
        txt_file.write_text("Content to delete.", encoding="utf-8")
        with open(txt_file, "rb") as f:
            upload_resp = doc_client.post(
                "/api/documents/upload",
                files={"file": ("delete_test.txt", f, "text/plain")},
            )
        doc_id = upload_resp.json()["id"]

        resp = doc_client.delete(f"/api/documents/{doc_id}")
        assert resp.status_code == 200
        assert resp.json()["deleted"] is True

        # Verify gone
        resp = doc_client.get(f"/api/documents/{doc_id}")
        assert resp.status_code == 404

    def test_search_endpoint(self, doc_client, tmp_path):
        """POST /api/documents/search finds relevant results."""
        txt_file = tmp_path / "search_test.txt"
        txt_file.write_text(
            "The divine council in ancient Israel included heavenly beings "
            "called sons of God who served in the assembly of the Most High.",
            encoding="utf-8",
        )
        with open(txt_file, "rb") as f:
            doc_client.post(
                "/api/documents/upload",
                files={"file": ("search_test.txt", f, "text/plain")},
            )

        resp = doc_client.post(
            "/api/documents/search",
            json={"query": "sons of God", "limit": 3},
        )
        assert resp.status_code == 200
        results = resp.json()
        assert len(results) > 0
        assert results[0]["score"] > 0

    def test_stats_endpoint(self, doc_client):
        """GET /api/documents/stats returns counts."""
        resp = doc_client.get("/api/documents/stats")
        assert resp.status_code == 200
        stats = resp.json()
        assert "documents" in stats
        assert "chunks" in stats

    def test_upload_unsupported_type(self, doc_client, tmp_path):
        """Unsupported file types return 400."""
        bad_file = tmp_path / "bad.exe"
        bad_file.write_text("not a document", encoding="utf-8")
        with open(bad_file, "rb") as f:
            resp = doc_client.post(
                "/api/documents/upload",
                files={"file": ("bad.exe", f, "application/octet-stream")},
            )
        assert resp.status_code == 400
