"""
berean/core/discovery.py — Serendipity engine: cross-dataset discovery.

Runs in the background on every user action and surfaces relevant results
from OTHER datasets that the user didn't explicitly search. Searches across:
  - Uploaded documents (Document RAG)
  - ATC corpus (Darwin's articles)
  - Divergence index (MT/LXX textual differences)
  - Canvas nodes (investigation notes across workspaces)
"""

import hashlib
import json
import sqlite3

import numpy as np

from berean.config import (
    ATC_DB_PATH,
    DISCOVERY_ENABLED,
    DISCOVERY_MAX_RESULTS,
    DISCOVERY_MIN_SIMILARITY,
)
from berean.core.embeddings import cosine_sim, embed_text, from_blob


# ── Term extraction ─────────────────────────────────────────────────────────


def extract_search_terms(
    action_type: str,
    context: dict,
    conn: sqlite3.Connection,
) -> list[str]:
    """
    Extract ambient search terms from a user action.

    action_type: "verse_lookup", "word_study", "document_read", "chat_message"
    context: varies by type:
      - verse_lookup: {"book": "DEU", "chapter": 32, "verse": 8}
      - word_study: {"strongs": "H430", "gloss": "God, gods"}
      - document_read: {"document_id": 5, "title": "..."}
      - chat_message: {"message": "What does Deut 32:8 say about..."}

    Returns a list of search query strings to try.
    """
    terms = []

    if action_type == "verse_lookup":
        book = context.get("book", "")
        chapter = context.get("chapter", 0)
        verse = context.get("verse", 0)

        if book and chapter and verse:
            # Build a human-readable reference
            ref_str = f"{book} {chapter}:{verse}"

            # Extract Hebrew glosses from words_mt for that verse
            rows = conn.execute(
                """SELECT DISTINCT gloss_en FROM words_mt
                   WHERE book = ? AND chapter = ? AND verse = ?
                   AND gloss_en IS NOT NULL AND gloss_en != ''
                   ORDER BY word_position""",
                (book, chapter, verse),
            ).fetchall()

            stop_words = {
                "the", "a", "an", "of", "to", "and", "in", "for", "is",
                "are", "was", "were", "be", "been", "not", "no", "with",
                "from", "by", "on", "at", "that", "this", "which", "who",
                "he", "she", "it", "his", "her", "its", "they", "them",
                "their", "you", "your", "all", "will", "shall", "or", "but",
            }
            key_terms = []
            seen = set()
            for row in rows:
                raw = row["gloss_en"].strip()
                short = raw.split(",")[0].split(";")[0].split("(")[0].strip()
                for word in short.split():
                    w = word.strip(".,;:!?").lower()
                    if len(w) > 2 and w not in stop_words and w not in seen:
                        seen.add(w)
                        key_terms.append(word.strip(".,;:!?"))
                        break

            if key_terms:
                terms.append(f"{ref_str} {' '.join(key_terms[:8])}")
            else:
                terms.append(ref_str)

    elif action_type == "word_study":
        strongs = context.get("strongs", "")
        gloss = context.get("gloss", "")
        if strongs:
            query = strongs
            if gloss:
                query += f" {gloss}"
            terms.append(query)

    elif action_type == "document_read":
        title = context.get("title", "")
        if title:
            terms.append(title)

    elif action_type == "chat_message":
        message = context.get("message", "")
        if message:
            # Use the message text directly; trim to a reasonable length
            terms.append(message[:500])

    return terms


# ── Data source searchers ───────────────────────────────────────────────────


def _search_documents(query: str, conn: sqlite3.Connection, limit: int = 10) -> list[dict]:
    """Search uploaded documents across ALL workspaces."""
    from berean.core.documents import search_documents
    results = search_documents(query, conn, limit=limit, workspace_id=None)
    out = []
    for r in results:
        # Look up workspace_id for this document
        doc_row = conn.execute(
            "SELECT workspace_id FROM documents WHERE id = ?",
            (r["document_id"],),
        ).fetchone()
        ws_id = doc_row["workspace_id"] if doc_row else 1

        # Get workspace name
        ws_row = conn.execute(
            "SELECT name FROM workspaces WHERE id = ?", (ws_id,)
        ).fetchone()
        ws_name = ws_row["name"] if ws_row else f"Workspace {ws_id}"

        out.append({
            "score": r["score"],
            "source_type": "document",
            "source_id": f"doc-{r['document_id']}-{r['chunk_index']}",
            "source_workspace_id": ws_id,
            "source_workspace": ws_name,
            "title": r["title"],
            "snippet": (r["chunk_text"] or "")[:200],
            "page_number": r.get("page_number"),
        })
    return out


def _search_atc(query: str, limit: int = 10) -> list[dict]:
    """Search ATC corpus."""
    from berean.core.atc import query_atc
    results = query_atc(query, limit=limit)
    out = []
    for r in results:
        # Create a stable ID from the chunk text
        text_hash = hashlib.md5((r.get("chunk_text", "") or "").encode()).hexdigest()[:12]
        out.append({
            "score": r["score"],
            "source_type": "atc",
            "source_id": f"atc-{text_hash}",
            "source_workspace_id": None,
            "source_workspace": "ATC Corpus",
            "title": r.get("title", "ATC Article"),
            "snippet": (r.get("chunk_text", "") or "")[:200],
            "page_number": None,
        })
    return out


def _search_divergences(query: str, conn: sqlite3.Connection, limit: int = 10) -> list[dict]:
    """Search divergence index by text match on readings and consensus."""
    # Extract meaningful keywords (3+ chars) for LIKE matching
    stop_words = {
        "the", "a", "an", "of", "to", "and", "in", "for", "is", "are",
        "was", "were", "be", "not", "with", "from", "by", "on", "at",
        "that", "this", "what", "does", "say", "about", "how",
    }
    keywords = [
        w for w in query.split()
        if len(w) >= 3 and w.lower() not in stop_words
    ][:6]  # limit to avoid overly complex queries

    if not keywords:
        # Fall back to the first 3+ char word
        keywords = [w for w in query.split() if len(w) >= 3][:1]
    if not keywords:
        return []

    # Build OR conditions for each keyword across all text fields
    conditions = []
    params = []
    for kw in keywords:
        pattern = f"%{kw}%"
        conditions.append(
            "(mt_reading LIKE ? OR lxx_reading LIKE ? OR "
            "scholarly_consensus LIKE ? OR reference LIKE ?)"
        )
        params.extend([pattern, pattern, pattern, pattern])

    where_clause = " OR ".join(conditions)
    params.append(limit)

    rows = conn.execute(
        f"""SELECT id, reference, category, mt_reading, lxx_reading,
                  scholarly_consensus
           FROM divergences
           WHERE {where_clause}
           LIMIT ?""",
        params,
    ).fetchall()

    if not rows:
        return []

    # Score by embedding similarity
    query_emb = embed_text(query)
    out = []
    for row in rows:
        combined_text = " ".join(filter(None, [
            row["reference"],
            row["mt_reading"],
            row["lxx_reading"],
            row["scholarly_consensus"],
        ]))
        result_emb = embed_text(combined_text[:500])
        score = cosine_sim(query_emb, result_emb)

        out.append({
            "score": round(score, 4),
            "source_type": "divergence",
            "source_id": f"div-{row['id']}",
            "source_workspace_id": None,
            "source_workspace": "Divergence Index",
            "title": f"{row['reference']} ({row['category'] or 'uncat.'})",
            "snippet": (row["mt_reading"] or "")[:100] + " / " + (row["lxx_reading"] or "")[:100],
            "page_number": None,
        })

    out.sort(key=lambda x: x["score"], reverse=True)
    return out[:limit]


def _search_canvas_nodes(query: str, conn: sqlite3.Connection, limit: int = 10) -> list[dict]:
    """Search canvas nodes by text match on content JSON across ALL workspaces."""
    # Extract meaningful keywords for LIKE matching
    stop_words = {
        "the", "a", "an", "of", "to", "and", "in", "for", "is", "are",
        "was", "were", "be", "not", "with", "from", "by", "on", "at",
        "that", "this", "what", "does", "say", "about", "how",
    }
    keywords = [
        w for w in query.split()
        if len(w) >= 3 and w.lower() not in stop_words
    ][:6]

    if not keywords:
        keywords = [w for w in query.split() if len(w) >= 3][:1]
    if not keywords:
        return []

    conditions = []
    params = []
    for kw in keywords:
        pattern = f"%{kw}%"
        conditions.append("n.content LIKE ?")
        params.append(pattern)

    where_clause = " OR ".join(conditions)
    params.append(limit)

    rows = conn.execute(
        f"""SELECT n.id, n.workspace_id, n.node_type, n.content,
                  w.name as workspace_name
           FROM canvas_nodes n
           JOIN workspaces w ON n.workspace_id = w.id
           WHERE {where_clause}
           LIMIT ?""",
        params,
    ).fetchall()

    if not rows:
        return []

    query_emb = embed_text(query)
    out = []
    for row in rows:
        # Parse content JSON to extract title and body
        try:
            content = json.loads(row["content"])
        except (json.JSONDecodeError, TypeError):
            content = {"title": "", "body": row["content"] or ""}

        title = content.get("title", "Canvas Node")
        body = content.get("body", "")
        combined = f"{title} {body}"

        result_emb = embed_text(combined[:500])
        score = cosine_sim(query_emb, result_emb)

        out.append({
            "score": round(score, 4),
            "source_type": "canvas_node",
            "source_id": f"node-{row['id']}",
            "source_workspace_id": row["workspace_id"],
            "source_workspace": row["workspace_name"],
            "title": title or f"Node #{row['id']}",
            "snippet": (body or "")[:200],
            "page_number": None,
        })

    out.sort(key=lambda x: x["score"], reverse=True)
    return out[:limit]


# ── Why explanation generator ───────────────────────────────────────────────


def generate_why(query_terms: list[str], result: dict) -> str:
    """
    Generate a human-readable explanation of why this result is relevant.

    Examples:
    - "Matches 'divine council' from your verse lookup (DEU.32.8)"
    - "ATC article discusses the same topic as your word study (H430)"
    - "Document mentions concepts from your current research"
    """
    source_type = result.get("source_type", "")
    title = result.get("title", "")

    # Build a short summary of the query
    query_summary = query_terms[0] if query_terms else "your research"
    # Trim long queries for display
    if len(query_summary) > 60:
        query_summary = query_summary[:57] + "..."

    if source_type == "atc":
        return f"ATC article '{title}' relates to '{query_summary}'"
    elif source_type == "document":
        return f"Document '{title}' matches '{query_summary}'"
    elif source_type == "divergence":
        return f"Divergence {title} connects to '{query_summary}'"
    elif source_type == "canvas_node":
        ws = result.get("source_workspace", "another workspace")
        return f"Canvas note in '{ws}' relates to '{query_summary}'"
    else:
        return f"Related to '{query_summary}'"


# ── Main discovery function ─────────────────────────────────────────────────


def discover(
    action_type: str,
    context: dict,
    workspace_id: int,
    conn: sqlite3.Connection,
    min_similarity: float | None = None,
    max_results: int | None = None,
) -> list[dict]:
    """
    Run discovery across all data sources.

    For each search term from extract_search_terms():
    1. Search uploaded documents (all workspaces)
    2. Search ATC corpus
    3. Search divergence index (text match)
    4. Search canvas nodes (text match across all workspaces)

    Then:
    5. Filter by min_similarity threshold
    6. Remove results from the CURRENT workspace (cross-dataset only)
    7. Remove already-seen results (check discovery_seen table)
    8. Deduplicate (same source, keep highest score)
    9. Generate a "why" explanation for each result
    10. Sort by score, take top max_results
    """
    if not DISCOVERY_ENABLED:
        return []

    if min_similarity is None:
        min_similarity = DISCOVERY_MIN_SIMILARITY
    if max_results is None:
        max_results = DISCOVERY_MAX_RESULTS

    # Extract search terms from the user action
    terms = extract_search_terms(action_type, context, conn)
    if not terms:
        return []

    all_results = []

    for term in terms:
        # 1. Search documents
        try:
            all_results.extend(_search_documents(term, conn, limit=10))
        except Exception:
            pass

        # 2. Search ATC
        try:
            all_results.extend(_search_atc(term, limit=10))
        except Exception:
            pass

        # 3. Search divergences
        try:
            all_results.extend(_search_divergences(term, conn, limit=10))
        except Exception:
            pass

        # 4. Search canvas nodes
        try:
            all_results.extend(_search_canvas_nodes(term, conn, limit=10))
        except Exception:
            pass

    # 5. Filter by minimum similarity
    all_results = [r for r in all_results if r["score"] >= min_similarity]

    # 6. Remove results from the current workspace
    #    Documents and canvas nodes have workspace IDs; ATC and divergences don't
    filtered = []
    for r in all_results:
        ws_id = r.get("source_workspace_id")
        # Keep results that have no workspace (ATC, divergences)
        # or are from a DIFFERENT workspace
        if ws_id is None or ws_id != workspace_id:
            filtered.append(r)
    all_results = filtered

    # 7. Remove already-seen results
    if all_results:
        seen_rows = conn.execute(
            "SELECT source_type, source_id FROM discovery_seen WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()
        seen_set = {(row["source_type"], row["source_id"]) for row in seen_rows}
        all_results = [
            r for r in all_results
            if (r["source_type"], r["source_id"]) not in seen_set
        ]

    # 8. Deduplicate: keep highest score per source_id
    best = {}
    for r in all_results:
        key = r["source_id"]
        if key not in best or r["score"] > best[key]["score"]:
            best[key] = r
    all_results = list(best.values())

    # 9. Generate "why" explanation for each result
    for r in all_results:
        r["why"] = generate_why(terms, r)

    # 10. Sort by score descending, take top max_results
    all_results.sort(key=lambda x: x["score"], reverse=True)
    results = all_results[:max_results]

    # Clean up internal fields before returning
    for r in results:
        r.pop("source_workspace_id", None)

    return results


# ── Dismiss ─────────────────────────────────────────────────────────────────


def dismiss_discovery(
    conn: sqlite3.Connection,
    workspace_id: int,
    source_type: str,
    source_id: str,
) -> None:
    """Mark a discovery as seen so it won't appear again."""
    conn.execute(
        """INSERT INTO discovery_seen (workspace_id, source_type, source_id)
           VALUES (?, ?, ?)""",
        (workspace_id, source_type, source_id),
    )
    conn.commit()
