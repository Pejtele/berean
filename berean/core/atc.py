"""
berean/core/atc.py — ATC (A True Church) corpus search integration.

Queries a local copy of the ATC RAG database using sentence_transformers
embeddings and cosine similarity. The database schema is:

  pages(id, url, title)
  chunks(id, page_id, chunk_index, chunk_text, embedding)

Embeddings are from the all-MiniLM-L6-v2 model, stored as BLOB (numpy bytes).

Usage:
  Copy atc.db from the ATC RAG machine to data/atc/atc.db, then:

    from berean.core.atc import query_atc, atc_on_verse, atc_stats
    results = query_atc("sons of God genesis 6")
    results = atc_on_verse("DEU.32.8")
    stats   = atc_stats()
"""

import sqlite3
import numpy as np
from pathlib import Path

from berean.config import ATC_DB_PATH, ATC_MODEL_NAME, DB_PATH


# Lazy-loaded model — expensive to import, so only load when first needed.
_model = None


def _get_model():
    """Load the sentence_transformers model on first use (~1-2s cold start)."""
    global _model
    if _model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer(ATC_MODEL_NAME)
        except ImportError:
            raise RuntimeError(
                "sentence_transformers is not installed. "
                "Install it with: pip install sentence-transformers"
            )
    return _model


def _from_blob(blob: bytes) -> np.ndarray:
    """Deserialize a numpy float32 vector from a BLOB."""
    return np.frombuffer(blob, dtype=np.float32)


def _cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two vectors."""
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def _atc_available() -> bool:
    """Check if the ATC database file exists."""
    return ATC_DB_PATH.exists()


def query_atc(query: str, limit: int = 5) -> list[dict]:
    """
    Search ATC corpus for a topic.

    Returns list of dicts: [{score, url, title, chunk_index, chunk_text}]
    sorted by relevance (highest first).

    Opens its own connection to atc.db (from config).
    Loads model lazily on first call.
    If atc.db doesn't exist, returns empty list gracefully.
    """
    if not _atc_available():
        return []

    model = _get_model()
    query_embedding = model.encode(query, normalize_embeddings=True)

    conn = sqlite3.connect(str(ATC_DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("""
            SELECT c.chunk_text, c.chunk_index, c.embedding, p.url, p.title
            FROM chunks c
            JOIN pages p ON c.page_id = p.id
        """).fetchall()

        results = []
        for row in rows:
            stored_emb = _from_blob(row["embedding"])
            score = _cosine_sim(query_embedding, stored_emb)
            results.append({
                "score": round(score, 4),
                "url": row["url"],
                "title": row["title"],
                "chunk_index": row["chunk_index"],
                "chunk_text": row["chunk_text"],
            })

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:limit]

    finally:
        conn.close()


def _enrich_reference(reference: str) -> str:
    """
    Enrich a verse reference with key terms from berean.db.

    Given a canonical reference like "DEU.32.8", look up the English glosses
    of the Hebrew words in that verse and append the most meaningful ones
    to the search query. This helps the semantic search find relevant
    ATC passages that discuss the verse's theological content.

    Falls back to just the human-readable reference if berean.db is unavailable.
    """
    # Parse canonical reference (BOOK.CHAPTER.VERSE)
    parts = reference.replace(".", " ").split()
    if len(parts) != 3:
        return reference

    book_id = parts[0].upper()
    try:
        chapter = int(parts[1])
        verse = int(parts[2])
    except ValueError:
        return reference

    # Build a human-readable reference for the query
    human_ref = f"{book_id} {chapter}:{verse}"

    if not DB_PATH.exists():
        return human_ref

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        # Look up the English name for the book
        book_row = conn.execute(
            "SELECT name_en FROM book_names WHERE book_id = ?", (book_id,)
        ).fetchone()
        if book_row:
            human_ref = f"{book_row['name_en']} {chapter}:{verse}"

        # Get key English glosses from the verse's Hebrew words
        word_rows = conn.execute(
            """SELECT DISTINCT gloss_en FROM words_mt
               WHERE book = ? AND chapter = ? AND verse = ?
               AND gloss_en IS NOT NULL AND gloss_en != ''
               ORDER BY word_position""",
            (book_id, chapter, verse),
        ).fetchall()

        # Extract short, meaningful terms from Hebrew word glosses.
        # Glosses are full lexicon definitions; we take only the first
        # meaningful word from each to build a concise search query.
        stop_words = {
            "the", "a", "an", "of", "to", "and", "in", "for", "is", "are",
            "was", "were", "be", "been", "not", "no", "with", "from", "by",
            "on", "at", "that", "this", "which", "who", "whom", "he", "she",
            "it", "his", "her", "its", "they", "them", "their", "you", "your",
            "all", "each", "every", "will", "shall", "or", "but", "as", "if",
            "properly", "specifically", "especially", "generally", "literally",
            "figuratively", "i.e.", "etc.", "used", "adj.", "namely",
            "ordinary", "sense", "various", "applications", "wide", "widest",
        }
        seen = set()
        key_terms = []
        for row in word_rows:
            raw_gloss = row["gloss_en"].strip()
            # Take only the first phrase before comma/semicolon/parenthesis
            short = raw_gloss.split(",")[0].split(";")[0].split("(")[0].strip()
            # Extract the first meaningful word from this phrase
            for word in short.split():
                w_clean = word.strip(".,;:!?")
                w_lower = w_clean.lower()
                if len(w_lower) <= 2 or w_lower in stop_words or w_lower in seen:
                    continue
                seen.add(w_lower)
                key_terms.append(w_clean)
                break  # Only take the first meaningful word per gloss

        if key_terms:
            # Take up to 8 distinctive terms for a focused query
            return f"{human_ref} {' '.join(key_terms[:8])}"
        return human_ref

    finally:
        conn.close()


def atc_on_verse(reference: str, limit: int = 5) -> list[dict]:
    """
    Check if Darwin addressed a specific verse.

    Generates an enriched search query from the reference by looking up
    the verse's key terms from berean.db (e.g., "DEU.32.8" ->
    "Deuteronomy 32:8 divided nations sons Most High").

    Returns same format as query_atc:
      [{score, url, title, chunk_index, chunk_text}]
    """
    enriched_query = _enrich_reference(reference)
    return query_atc(enriched_query, limit=limit)


def atc_stats() -> dict:
    """Return {pages: int, chunks: int} from atc.db.

    Returns zeros if the database is not available.
    """
    if not _atc_available():
        return {"pages": 0, "chunks": 0}

    conn = sqlite3.connect(str(ATC_DB_PATH))
    try:
        pages = conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
        chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return {"pages": pages, "chunks": chunks}
    finally:
        conn.close()
