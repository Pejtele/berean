"""
berean/core/documents.py — Document upload, chunking, embedding, and semantic search.

Supports PDF, DOCX, TXT, MD, and HTML files. Documents are chunked into
~512-word segments with 50-word overlap, embedded with all-MiniLM-L6-v2,
and stored in SQLite for brute-force cosine similarity search (same
approach as the ATC RAG module).
"""

import re
import sqlite3
from html.parser import HTMLParser
from io import StringIO
from pathlib import Path

import numpy as np

from berean.core.embeddings import embed_texts, embed_text, from_blob, to_blob, cosine_sim


# ── Text extraction ──────────────────────────────────────────────────────────

def _extract_pdf(file_path: Path) -> tuple[str, int]:
    """Extract text from PDF. Returns (text, page_count).

    Tries PyMuPDF (fitz) first, falls back to pdfplumber.
    """
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(str(file_path))
        pages = []
        for page in doc:
            pages.append(page.get_text())
        doc.close()
        return "\n\n".join(pages), len(pages)
    except ImportError:
        pass

    try:
        import pdfplumber
        pages = []
        with pdfplumber.open(str(file_path)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                pages.append(text)
        return "\n\n".join(pages), len(pages)
    except ImportError:
        raise RuntimeError(
            "No PDF library available. Install PyMuPDF or pdfplumber: "
            "pip install PyMuPDF  OR  pip install pdfplumber"
        )


def _extract_docx(file_path: Path) -> str:
    """Extract text from DOCX."""
    try:
        import docx
        doc = docx.Document(str(file_path))
        return "\n\n".join(para.text for para in doc.paragraphs if para.text.strip())
    except ImportError:
        raise RuntimeError(
            "python-docx is not installed. Install with: pip install python-docx"
        )


class _HTMLStripper(HTMLParser):
    """Simple HTML tag stripper."""

    def __init__(self):
        super().__init__()
        self.result = StringIO()

    def handle_data(self, d):
        self.result.write(d)

    def get_text(self):
        return self.result.getvalue()


def _strip_html(html_text: str) -> str:
    """Strip HTML tags, return plain text."""
    stripper = _HTMLStripper()
    stripper.feed(html_text)
    return stripper.get_text()


def _extract_text(file_path: Path, doc_type: str | None = None) -> tuple[str, int | None]:
    """
    Extract text from a file. Returns (text, page_count).
    page_count is only set for PDFs; None for other types.
    """
    if doc_type is None:
        doc_type = file_path.suffix.lstrip(".").lower()

    if doc_type == "pdf":
        return _extract_pdf(file_path)
    elif doc_type == "docx":
        text = _extract_docx(file_path)
        return text, None
    elif doc_type in ("txt", "md"):
        text = file_path.read_text(encoding="utf-8", errors="replace")
        return text, None
    elif doc_type in ("html", "htm"):
        raw = file_path.read_text(encoding="utf-8", errors="replace")
        text = _strip_html(raw)
        return text, None
    else:
        # Try reading as plain text
        text = file_path.read_text(encoding="utf-8", errors="replace")
        return text, None


# ── Chunking ─────────────────────────────────────────────────────────────────

def _split_sentences(text: str) -> list[str]:
    """Split text into sentences (approximate)."""
    # Split on sentence-ending punctuation followed by whitespace
    sentences = re.split(r'(?<=[.!?])\s+', text)
    return [s.strip() for s in sentences if s.strip()]


def _chunk_text(text: str, chunk_size: int = 512, overlap: int = 50) -> list[str]:
    """
    Split text into chunks of approximately `chunk_size` words with
    `overlap` words of overlap between consecutive chunks.

    Uses sentence boundaries to avoid splitting mid-sentence where possible.
    """
    sentences = _split_sentences(text)
    if not sentences:
        return []

    chunks = []
    current_words = []
    current_count = 0

    for sentence in sentences:
        words = sentence.split()
        word_count = len(words)

        if current_count + word_count > chunk_size and current_count > 0:
            # Save current chunk
            chunks.append(" ".join(current_words))

            # Keep overlap words for next chunk
            if overlap > 0 and len(current_words) > overlap:
                current_words = current_words[-overlap:]
                current_count = len(current_words)
            else:
                current_words = []
                current_count = 0

        current_words.extend(words)
        current_count += word_count

    # Don't forget the last chunk
    if current_words:
        chunks.append(" ".join(current_words))

    return chunks


def _chunk_pdf_text(text: str, page_count: int, chunk_size: int = 512, overlap: int = 50) -> list[dict]:
    """
    Chunk PDF text while tracking page numbers.

    Returns list of {chunk_text, page_number} dicts.
    Page breaks are detected by the double-newline separators from extraction.
    """
    # Split by page boundaries (double newlines from extraction)
    pages = text.split("\n\n")

    results = []
    current_words = []
    current_count = 0
    current_page = 1

    for page_idx, page_text in enumerate(pages, start=1):
        sentences = _split_sentences(page_text)

        for sentence in sentences:
            words = sentence.split()
            word_count = len(words)

            if current_count + word_count > chunk_size and current_count > 0:
                results.append({
                    "chunk_text": " ".join(current_words),
                    "page_number": current_page,
                })

                if overlap > 0 and len(current_words) > overlap:
                    current_words = current_words[-overlap:]
                    current_count = len(current_words)
                else:
                    current_words = []
                    current_count = 0

                current_page = page_idx

            if not current_words:
                current_page = page_idx

            current_words.extend(words)
            current_count += word_count

    if current_words:
        results.append({
            "chunk_text": " ".join(current_words),
            "page_number": current_page,
        })

    return results


# ── Database operations ──────────────────────────────────────────────────────

def upload_document(
    conn: sqlite3.Connection,
    file_path: Path,
    title: str | None = None,
    doc_type: str | None = None,
    source: str = "upload",
) -> int:
    """
    Process a document: extract text, chunk, embed, and store.

    Returns the document ID.
    """
    file_path = Path(file_path)

    if doc_type is None:
        doc_type = file_path.suffix.lstrip(".").lower()

    if title is None:
        title = file_path.stem

    # Extract text
    content_text, page_count = _extract_text(file_path, doc_type)

    if not content_text.strip():
        raise ValueError(f"No text could be extracted from {file_path.name}")

    # Chunk text
    if doc_type == "pdf" and page_count:
        chunk_dicts = _chunk_pdf_text(content_text, page_count)
    else:
        raw_chunks = _chunk_text(content_text)
        chunk_dicts = [{"chunk_text": c, "page_number": None} for c in raw_chunks]

    if not chunk_dicts:
        raise ValueError(f"No chunks produced from {file_path.name}")

    # Embed all chunks in a batch
    chunk_texts = [cd["chunk_text"] for cd in chunk_dicts]
    embeddings = embed_texts(chunk_texts)

    # Store document
    cursor = conn.execute(
        """INSERT INTO documents (title, filename, doc_type, source, content_text, page_count)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (title, file_path.name, doc_type, source, content_text, page_count),
    )
    doc_id = cursor.lastrowid

    # Store chunks with embeddings
    for i, (cd, emb) in enumerate(zip(chunk_dicts, embeddings)):
        conn.execute(
            """INSERT INTO document_chunks (document_id, chunk_index, chunk_text, page_number, embedding)
               VALUES (?, ?, ?, ?, ?)""",
            (doc_id, i, cd["chunk_text"], cd["page_number"], to_blob(emb)),
        )

    conn.commit()
    return doc_id


def search_documents(
    query: str,
    conn: sqlite3.Connection,
    limit: int = 5,
    workspace_id: int | None = None,
) -> list[dict]:
    """
    Semantic search across all uploaded documents.

    Returns [{score, document_id, title, chunk_text, chunk_index, page_number}]
    sorted by relevance (highest first).
    """
    query_embedding = embed_text(query)

    # Build query with optional workspace filter
    sql = """
        SELECT c.chunk_text, c.chunk_index, c.page_number, c.embedding,
               c.document_id, d.title
        FROM document_chunks c
        JOIN documents d ON c.document_id = d.id
    """
    params = []
    if workspace_id is not None:
        sql += " WHERE d.workspace_id = ?"
        params.append(workspace_id)

    rows = conn.execute(sql, params).fetchall()

    results = []
    for row in rows:
        stored_emb = from_blob(row["embedding"])
        score = cosine_sim(query_embedding, stored_emb)
        results.append({
            "score": round(score, 4),
            "document_id": row["document_id"],
            "title": row["title"],
            "chunk_text": row["chunk_text"],
            "chunk_index": row["chunk_index"],
            "page_number": row["page_number"],
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]


def list_documents(conn: sqlite3.Connection, workspace_id: int | None = None) -> list[dict]:
    """List all documents with metadata."""
    sql = "SELECT id, workspace_id, title, filename, doc_type, source, page_count, uploaded_at, tags FROM documents"
    params = []
    if workspace_id is not None:
        sql += " WHERE workspace_id = ?"
        params.append(workspace_id)
    sql += " ORDER BY uploaded_at DESC"

    rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def get_document(conn: sqlite3.Connection, doc_id: int) -> dict | None:
    """Get document detail with full text."""
    row = conn.execute(
        "SELECT * FROM documents WHERE id = ?", (doc_id,)
    ).fetchone()
    if row is None:
        return None

    doc = dict(row)

    # Get chunk count
    chunk_count = conn.execute(
        "SELECT COUNT(*) FROM document_chunks WHERE document_id = ?", (doc_id,)
    ).fetchone()[0]
    doc["chunk_count"] = chunk_count

    return doc


def delete_document(conn: sqlite3.Connection, doc_id: int) -> bool:
    """Delete document and its chunks. Returns True if found."""
    row = conn.execute("SELECT id FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if row is None:
        return False

    conn.execute("DELETE FROM document_chunks WHERE document_id = ?", (doc_id,))
    conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    conn.commit()
    return True


def document_stats(conn: sqlite3.Connection) -> dict:
    """Return {documents: int, chunks: int}."""
    docs = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    chunks = conn.execute("SELECT COUNT(*) FROM document_chunks").fetchone()[0]
    return {"documents": docs, "chunks": chunks}
