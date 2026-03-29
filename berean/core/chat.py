"""
berean/core/chat.py — LLM chat with Berean data grounding.

Provides a chat interface that:
1. Extracts verse references and terms from user queries
2. Gathers relevant data from Berean's databases (parallel lookup, ATC RAG, documents)
3. Builds a grounded system prompt with that data
4. Sends everything to a local LLM (Ollama / LM Studio) via the OpenAI-compatible API
5. Supports both blocking and streaming responses

The LLM client uses the `openai` Python package pointed at whatever base_url
is configured in config.toml (default: Ollama on localhost:11434).
"""

import json
import logging
import os
import re
import sqlite3
from typing import Generator

from berean.config import LLM_PROVIDER, LLM_BASE_URL, LLM_MODEL, LLM_API_KEY_ENV

logger = logging.getLogger(__name__)

# ── Lazy-loaded OpenAI client ────────────────────────────────────────────────

_client = None


def _get_client():
    """Create and cache an OpenAI client pointed at the configured LLM backend."""
    global _client
    if _client is not None:
        return _client

    try:
        from openai import OpenAI
    except ImportError:
        raise RuntimeError(
            "The 'openai' package is required for chat. "
            "Install it with: pip install openai"
        )

    if LLM_PROVIDER == "anthropic":
        api_key = os.environ.get(LLM_API_KEY_ENV, "")
        if not api_key:
            raise RuntimeError(
                f"Anthropic provider requires the {LLM_API_KEY_ENV} environment "
                "variable to be set."
            )
        _client = OpenAI(
            base_url="https://api.anthropic.com/v1",
            api_key=api_key,
        )
    else:
        # Local provider (Ollama, LM Studio, etc.)
        _client = OpenAI(
            base_url=LLM_BASE_URL,
            api_key="not-needed",
        )
    return _client


# ── Reference extraction ─────────────────────────────────────────────────────

# Patterns for extracting Bible references from natural language queries.
# These are intentionally broad to catch common forms.
_REFERENCE_PATTERNS = [
    # "Genesis 1:1", "1 Samuel 17:4", "Psalm 22:1-3"
    # The book name part: optional leading digit + space, then 1-2 capitalized words.
    # Using a word boundary before and a lookahead for chapter:verse to avoid
    # capturing preceding words like "does" or "at".
    re.compile(
        r'(?:^|(?<=\s))(\d\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?'   # "1 Samuel" or "1 Kings"
        r'|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)'                      # "Genesis" or "Song of"
        r'\s+(\d+):(\d+)(?:-(\d+))?'
        r'(?=\s|[,;.!?\)]|$)',                                    # word boundary
        re.MULTILINE,
    ),
    # "GEN.1.1", "DEU.32.8" (canonical dot format)
    re.compile(r'\b([A-Z]{2,5})\.(\d+)\.(\d+)\b'),
    # Case-insensitive abbreviated form: "Deut 32:8", "Gen 1:1"
    re.compile(
        r'(?:^|(?<=\s))(\d\s*[A-Za-z]{2,10}|[A-Za-z]{2,15})'
        r'\s+(\d+):(\d+)(?:-(\d+))?'
        r'(?=\s|[,;.!?\)]|$)',
        re.MULTILINE,
    ),
]


def extract_references(query: str) -> list[str]:
    """
    Extract verse reference strings from a user query.

    Returns a list of reference strings suitable for passing to parse_reference()
    or parallel_lookup(). De-duplicates while preserving order.
    """
    found = []
    seen = set()

    for pattern in _REFERENCE_PATTERNS:
        for match in pattern.finditer(query):
            groups = match.groups()
            if len(groups) == 4:
                # "Book chapter:verse" format
                book, chapter, verse_start, verse_end = groups
                ref = f"{book.strip()} {chapter}:{verse_start}"
                if verse_end:
                    ref += f"-{verse_end}"
            elif len(groups) == 3:
                # "BOOK.CH.VS" canonical format
                ref = f"{groups[0]}.{groups[1]}.{groups[2]}"
            else:
                continue

            if ref not in seen:
                seen.add(ref)
                found.append(ref)

    return found


# ── Context building ─────────────────────────────────────────────────────────

def build_context(query: str, conn: sqlite3.Connection) -> dict:
    """
    Analyze the user's question and gather relevant Berean data.

    Steps:
    1. Extract verse references from the query
    2. For each reference: run parallel_lookup() to get MT/LXX/translations/divergence
    3. Query ATC RAG with the query text
    4. Query uploaded documents RAG
    5. Return structured context dict

    The returned dict has keys:
      - references_found: list of extracted reference strings
      - verses: list of parallel_lookup results (one per reference)
      - atc_results: list of ATC corpus matches
      - doc_results: list of document search matches
      - errors: list of error messages for failed lookups
    """
    from berean.core.parallel import parallel_lookup
    from berean.core.atc import query_atc
    from berean.core.documents import search_documents

    context = {
        "references_found": [],
        "verses": [],
        "atc_results": [],
        "doc_results": [],
        "errors": [],
    }

    # 1. Extract and look up verse references
    refs = extract_references(query)
    context["references_found"] = refs

    for ref in refs:
        try:
            result = parallel_lookup(ref, conn, lang="en")
            context["verses"].append(result)
        except (ValueError, Exception) as e:
            context["errors"].append(f"Lookup failed for '{ref}': {e}")

    # 2. ATC RAG query
    try:
        atc_results = query_atc(query, limit=3)
        context["atc_results"] = atc_results
    except Exception as e:
        logger.debug(f"ATC query failed: {e}")

    # 3. Document RAG query
    try:
        doc_results = search_documents(query, conn, limit=3)
        # Filter to actually relevant results (score > 0.3)
        context["doc_results"] = [d for d in doc_results if d["score"] > 0.3]
    except Exception as e:
        logger.debug(f"Document search failed: {e}")

    return context


def format_system_prompt(context: dict) -> str:
    """
    Build the system prompt with Berean data context.

    The prompt instructs the LLM to act as a biblical research assistant
    and provides the gathered data for grounding its responses.
    """
    parts = [
        "You are a biblical research assistant with access to the Berean database. "
        "Berean contains the Masoretic Text (Hebrew OT), the Septuagint (Greek OT), "
        "English translations, a Hebrew-Greek word alignment index, and a divergence "
        "catalogue documenting differences between MT and LXX.",
        "",
        "When citing sources, use these markers:",
        "  [verse:BOOK.CH.VS] for verse references (e.g. [verse:DEU.32.8])",
        "  [divergence:BOOK.CH.VS] for divergence entries",
        "  [word:HNNNN] or [word:GNNNN] for Strong's numbers (e.g. [word:H430])",
        "  [doc:ID] for uploaded documents",
        "  [atc:URL] for ATC corpus articles",
        "",
        "Always cite your sources. Be scholarly but accessible. "
        "When discussing textual differences, present evidence from both traditions "
        "without dogmatic bias.",
    ]

    # Add verse data
    if context.get("verses"):
        parts.append("")
        parts.append("=== BEREAN DATA ===")
        for v in context["verses"]:
            ref = v.get("reference", {})
            ref_str = f"{ref.get('book', '?')}.{ref.get('chapter', '?')}.{ref.get('verse', '?')}"
            parts.append(f"\n--- Verse: {ref.get('book_name', ref.get('book', '?'))} "
                         f"{ref.get('chapter', '?')}:{ref.get('verse', '?')} ---")

            # MT data
            mt = v.get("mt")
            if mt:
                parts.append(f"MT Hebrew: {mt.get('hebrew', '(not available)')}")
                if mt.get("transliteration"):
                    parts.append(f"MT Transliteration: {mt['transliteration']}")
                if mt.get("words"):
                    word_entries = []
                    for w in mt["words"]:
                        entry = f"  {w.get('hebrew', '')} ({w.get('strongs', '')}) = {w.get('gloss', '')}"
                        word_entries.append(entry)
                    parts.append("MT Words:")
                    parts.extend(word_entries)

            # LXX data
            lxx = v.get("lxx")
            if lxx:
                parts.append(f"LXX Greek: {lxx.get('greek', '(not available)')}")
                if lxx.get("transliteration"):
                    parts.append(f"LXX Transliteration: {lxx['transliteration']}")
                if lxx.get("words"):
                    word_entries = []
                    for w in lxx["words"]:
                        entry = f"  {w.get('greek', '')} ({w.get('strongs', '')}) = {w.get('gloss', '')}"
                        word_entries.append(entry)
                    parts.append("LXX Words:")
                    parts.extend(word_entries)
                parts.append(f"LXX Mapping confidence: {lxx.get('confidence', 'unknown')}")

            # Translations
            translations = v.get("translations", [])
            if translations:
                parts.append("Translations:")
                for t in translations:
                    parts.append(f"  [{t.get('id', '?')}] ({t.get('language', '?')}): {t.get('text', '')}")

            # Divergence
            div = v.get("divergence")
            if div:
                parts.append(f"DIVERGENCE ({div.get('category', 'unknown')}):")
                parts.append(f"  MT reading: {div.get('mt_reading', '')}")
                parts.append(f"  LXX reading: {div.get('lxx_reading', '')}")
                if div.get("dss_witness"):
                    parts.append(f"  DSS witness: {div['dss_witness']}")
                if div.get("nt_citation"):
                    parts.append(f"  NT citation: {div['nt_citation']} (follows: {div.get('nt_follows', '?')})")
                if div.get("scholarly_consensus"):
                    parts.append(f"  Scholarly consensus: {div['scholarly_consensus']}")

    # Add ATC results
    if context.get("atc_results"):
        parts.append("")
        parts.append("=== ATC CORPUS RESULTS ===")
        for atc in context["atc_results"]:
            parts.append(f"\n[ATC: {atc.get('title', '?')} — {atc.get('url', '')}]")
            parts.append(f"Relevance score: {atc.get('score', 0)}")
            # Truncate chunk text to avoid overwhelming the context
            text = atc.get("chunk_text", "")
            if len(text) > 500:
                text = text[:500] + "..."
            parts.append(text)

    # Add document results
    if context.get("doc_results"):
        parts.append("")
        parts.append("=== UPLOADED DOCUMENT RESULTS ===")
        for doc in context["doc_results"]:
            parts.append(f"\n[Document #{doc.get('document_id', '?')}: {doc.get('title', '?')}]")
            parts.append(f"Relevance score: {doc.get('score', 0)}")
            text = doc.get("chunk_text", "")
            if len(text) > 500:
                text = text[:500] + "..."
            parts.append(text)

    return "\n".join(parts)


# ── Chat functions ───────────────────────────────────────────────────────────

def chat(
    query: str,
    conversation_history: list[dict],
    conn: sqlite3.Connection,
) -> dict:
    """
    Send a message to the LLM with Berean context.

    Args:
        query: The user's message text.
        conversation_history: Previous messages as [{"role": ..., "content": ...}].
        conn: Open SQLite connection to the Berean database.

    Returns:
        Dict with keys:
          - response: The assistant's response text.
          - context: The gathered Berean context dict (for transparency).
          - error: Error message if something failed, else None.
    """
    # 1. Build context
    context = build_context(query, conn)

    # 2. Format system prompt
    system_prompt = format_system_prompt(context)

    # 3. Call LLM
    try:
        client = _get_client()
        messages = [
            {"role": "system", "content": system_prompt},
            *conversation_history,
            {"role": "user", "content": query},
        ]
        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=messages,
        )
        text = response.choices[0].message.content
        return {"response": text, "context": context, "error": None}
    except Exception as e:
        error_msg = f"LLM error: {e}"
        logger.error(error_msg)
        return {"response": None, "context": context, "error": error_msg}


def chat_stream(
    query: str,
    conversation_history: list[dict],
    conn: sqlite3.Connection,
) -> Generator[str, None, None]:
    """
    Same as chat() but yields response chunks for streaming.

    Yields:
        String chunks of the assistant's response as they arrive.
        On error, yields a single chunk with the error message prefixed by "ERROR: ".
    """
    # 1. Build context
    context = build_context(query, conn)

    # 2. Format system prompt
    system_prompt = format_system_prompt(context)

    # 3. Stream from LLM
    try:
        client = _get_client()
        messages = [
            {"role": "system", "content": system_prompt},
            *conversation_history,
            {"role": "user", "content": query},
        ]
        stream = client.chat.completions.create(
            model=LLM_MODEL,
            messages=messages,
            stream=True,
        )
        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
    except Exception as e:
        logger.error(f"LLM streaming error: {e}")
        yield f"ERROR: {e}"


def check_llm_available() -> dict:
    """
    Check if the configured LLM backend is reachable.

    Returns:
        Dict with keys:
          - available: bool
          - provider: str
          - model: str
          - error: str or None
    """
    result = {
        "available": False,
        "provider": LLM_PROVIDER,
        "model": LLM_MODEL,
        "base_url": LLM_BASE_URL,
        "error": None,
    }

    try:
        client = _get_client()
        # Try listing models as a connectivity check
        client.models.list()
        result["available"] = True
    except Exception as e:
        result["error"] = str(e)

    return result


def parse_citations(text: str) -> list[dict]:
    """
    Extract citation markers from an LLM response.

    Looks for patterns like:
      [verse:DEU.32.8]
      [word:H430]
      [divergence:DEU.32.8]
      [doc:5]
      [atc:https://...]

    Returns a list of dicts: [{"type": ..., "value": ...}]
    """
    citations = []
    patterns = {
        "verse": re.compile(r'\[verse:([A-Z0-9]+\.\d+\.\d+)\]'),
        "word": re.compile(r'\[word:(H\d+|G\d+)\]'),
        "divergence": re.compile(r'\[divergence:([A-Z0-9]+\.\d+\.\d+)\]'),
        "doc": re.compile(r'\[doc:(\d+)\]'),
        "atc": re.compile(r'\[atc:([^\]]+)\]'),
    }

    for citation_type, pattern in patterns.items():
        for match in pattern.finditer(text):
            citations.append({
                "type": citation_type,
                "value": match.group(1),
            })

    return citations
