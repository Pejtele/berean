"""berean/core/wordstudy.py — Word study, reverse-map, and concept-study functions.

This module provides three main entry points:

  word_study(strongs, conn, lang, limit, offset)
      Returns all occurrences of a Strong's number (H- for Hebrew, G- for Greek)
      with verse text, paginated, plus a total_occurrences count.

  reverse_map(strongs, conn)
      For a Hebrew Strong's number, shows how the Hebrew was translated into Greek
      across the LXX, grouped by Greek word + Strong's, with percentage breakdowns
      and example verse references.

  concept_study(concept, conn, lang)
      Loads a named concept from data/seeds/concepts.json and collects word-study
      results for all the constituent Strong's numbers.  Handles both simple Strong's
      (e.g. "H430") and compound terms (e.g. "H1121+H430" for adjacent words).

  list_concepts()
      Returns the flat list of concept names and descriptions from concepts.json.
"""

import json
import sqlite3
from pathlib import Path

from berean import config


# ── Helpers ───────────────────────────────────────────────────────────────────

def _load_concepts() -> dict:
    """Load concepts.json from data/seeds/."""
    path = config.SEEDS_DIR / "concepts.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _pick_gloss(row, lang: str) -> str | None:
    """Return gloss_pl if lang=='pl' and it is populated, else gloss_en."""
    if lang == "pl":
        try:
            gloss_pl = row["gloss_pl"]
        except (IndexError, KeyError):
            gloss_pl = None
        if gloss_pl:
            return gloss_pl
    try:
        return row["gloss_en"]
    except (IndexError, KeyError):
        return None


# ── word_study ─────────────────────────────────────────────────────────────────

def word_study(
    strongs: str,
    conn: sqlite3.Connection,
    lang: str = "en",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """Return all occurrences of a Strong's number with verse text.

    Auto-detects H/G prefix:
      H-prefix → words_mt JOIN verses_mt
      G-prefix → words_lxx JOIN verses_lxx

    Args:
        strongs:  Strong's number, e.g. "H430" or "G2316".
        conn:     Open SQLite connection with row_factory = sqlite3.Row.
        lang:     "en" or "pl" — controls gloss language preference.
        limit:    Maximum occurrences to return (pagination page size).
        offset:   Number of occurrences to skip (pagination offset).

    Returns:
        Dict with keys: strongs, gloss, total_occurrences, occurrences.
        If no rows are found, gloss is None and occurrences is [].
    """
    prefix = strongs[0].upper() if strongs else ""

    if prefix == "H":
        # ── Masoretic Text ──────────────────────────────────────────────────
        total_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM words_mt WHERE strongs_number = ?",
            (strongs,),
        ).fetchone()
        total = total_row["cnt"] if total_row else 0

        rows = conn.execute(
            """SELECT w.hebrew_word, w.gloss_en, w.gloss_pl,
                      w.book, w.chapter, w.verse,
                      v.hebrew_text AS verse_text
               FROM words_mt w
               LEFT JOIN verses_mt v
                 ON v.book = w.book AND v.chapter = w.chapter AND v.verse = w.verse
               WHERE w.strongs_number = ?
               ORDER BY w.book, w.chapter, w.verse, w.word_position
               LIMIT ? OFFSET ?""",
            (strongs, limit, offset),
        ).fetchall()

        if not rows:
            return {
                "strongs": strongs,
                "gloss": None,
                "total_occurrences": total,
                "occurrences": [],
            }

        gloss = _pick_gloss(rows[0], lang)
        occurrences = [
            {
                "reference": {
                    "book": r["book"],
                    "chapter": r["chapter"],
                    "verse": r["verse"],
                },
                "word": r["hebrew_word"],
                "gloss": _pick_gloss(r, lang),
                "verse_text": r["verse_text"],
            }
            for r in rows
        ]

    elif prefix == "G":
        # ── Septuagint ─────────────────────────────────────────────────────
        total_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM words_lxx WHERE lxx_strongs_number = ?",
            (strongs,),
        ).fetchone()
        total = total_row["cnt"] if total_row else 0

        rows = conn.execute(
            """SELECT w.greek_word, w.gloss_en, w.gloss_pl,
                      w.book, w.chapter, w.verse,
                      v.greek_text AS verse_text
               FROM words_lxx w
               LEFT JOIN verses_lxx v
                 ON v.book = w.book AND v.chapter = w.chapter AND v.verse = w.verse
               WHERE w.lxx_strongs_number = ?
               ORDER BY w.book, w.chapter, w.verse, w.word_position
               LIMIT ? OFFSET ?""",
            (strongs, limit, offset),
        ).fetchall()

        if not rows:
            return {
                "strongs": strongs,
                "gloss": None,
                "total_occurrences": total,
                "occurrences": [],
            }

        gloss = _pick_gloss(rows[0], lang)
        occurrences = [
            {
                "reference": {
                    "book": r["book"],
                    "chapter": r["chapter"],
                    "verse": r["verse"],
                },
                "word": r["greek_word"],
                "gloss": _pick_gloss(r, lang),
                "verse_text": r["verse_text"],
            }
            for r in rows
        ]

    else:
        return {
            "strongs": strongs,
            "gloss": None,
            "total_occurrences": 0,
            "occurrences": [],
        }

    return {
        "strongs": strongs,
        "gloss": gloss,
        "total_occurrences": total,
        "occurrences": occurrences,
    }


# ── search_by_text ────────────────────────────────────────────────────────────

def search_by_text(
    query: str,
    conn: sqlite3.Connection,
    lang: str = "en",
    limit: int = 30,
) -> dict:
    """Search for a word across glosses, Hebrew/Greek text, and Strong's numbers.

    This is the fallback when the user types plain text (not a Strong's number
    and not a concept name).  It searches:
      1. English glosses in words_mt and words_lxx (LIKE %query%)
      2. Hebrew/Greek word text (exact or partial match)

    Returns dict with:
      mt_results: list of {strongs, gloss, word, count} — distinct Strong's numbers matching
      lxx_results: list of {strongs, gloss, word, count}
    """
    pattern = f"%{query}%"

    # Search MT glosses for matching Strong's numbers
    mt_rows = conn.execute(
        """SELECT strongs_number, gloss_en, gloss_pl, hebrew_word, COUNT(*) as cnt
           FROM words_mt
           WHERE gloss_en LIKE ? OR gloss_pl LIKE ? OR hebrew_word LIKE ?
           GROUP BY strongs_number
           ORDER BY cnt DESC
           LIMIT ?""",
        (pattern, pattern, pattern, limit),
    ).fetchall()

    mt_results = []
    for r in mt_rows:
        if r["strongs_number"]:
            mt_results.append({
                "strongs": r["strongs_number"],
                "gloss": _pick_gloss(r, lang),
                "word": r["hebrew_word"],
                "count": r["cnt"],
            })

    # Search LXX glosses
    lxx_rows = conn.execute(
        """SELECT lxx_strongs_number, gloss_en, gloss_pl, greek_word, COUNT(*) as cnt
           FROM words_lxx
           WHERE gloss_en LIKE ? OR gloss_pl LIKE ? OR greek_word LIKE ?
           GROUP BY lxx_strongs_number
           ORDER BY cnt DESC
           LIMIT ?""",
        (pattern, pattern, pattern, limit),
    ).fetchall()

    lxx_results = []
    for r in lxx_rows:
        if r["lxx_strongs_number"]:
            lxx_results.append({
                "strongs": r["lxx_strongs_number"],
                "gloss": _pick_gloss(r, lang),
                "word": r["greek_word"],
                "count": r["cnt"],
            })

    return {
        "query": query,
        "mt_results": mt_results,
        "lxx_results": lxx_results,
    }


# ── reverse_map ────────────────────────────────────────────────────────────────

def reverse_map(strongs: str, conn: sqlite3.Connection) -> dict:
    """Show how a Hebrew Strong's number was translated into Greek across the LXX.

    Queries the hebrew_greek_alignment table (populated by 'berean ingest catss').

    Args:
        strongs:  Hebrew Strong's number, e.g. "H430".
        conn:     Open SQLite connection with row_factory = sqlite3.Row.

    Returns:
        Dict with hebrew_strongs, hebrew_gloss, total_occurrences, translations.
        If the alignment table is empty or has no results for *strongs*, the
        returned dict also contains a "note" key explaining the situation.
    """
    _EMPTY_NOTE = (
        "CATSS alignment data not yet ingested. "
        "Run 'berean ingest catss' for precise results."
    )

    # ── Check if alignment table has ANY rows ─────────────────────────────
    any_row = conn.execute(
        "SELECT 1 FROM hebrew_greek_alignment LIMIT 1"
    ).fetchone()

    if any_row is None:
        return {
            "hebrew_strongs": strongs,
            "hebrew_gloss": None,
            "total_occurrences": 0,
            "translations": [],
            "note": _EMPTY_NOTE,
        }

    # ── Count occurrences for this strongs ────────────────────────────────
    total_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM hebrew_greek_alignment WHERE hebrew_strongs = ?",
        (strongs,),
    ).fetchone()
    total = total_row["cnt"] if total_row else 0

    if total == 0:
        return {
            "hebrew_strongs": strongs,
            "hebrew_gloss": None,
            "total_occurrences": 0,
            "translations": [],
        }

    # ── Look up Hebrew gloss from words_mt ────────────────────────────────
    gloss_row = conn.execute(
        "SELECT gloss_en FROM words_mt WHERE strongs_number = ? LIMIT 1",
        (strongs,),
    ).fetchone()
    hebrew_gloss = gloss_row["gloss_en"] if gloss_row else None

    # ── Group by (greek_word, greek_strongs), count ───────────────────────
    group_rows = conn.execute(
        """SELECT greek_word, greek_strongs, COUNT(*) AS cnt
           FROM hebrew_greek_alignment
           WHERE hebrew_strongs = ?
           GROUP BY greek_word, greek_strongs
           ORDER BY cnt DESC""",
        (strongs,),
    ).fetchall()

    translations = []
    for grp in group_rows:
        greek_word = grp["greek_word"]
        greek_strongs_val = grp["greek_strongs"]
        count = grp["cnt"]
        percentage = round(count / total * 100, 1)

        # Up to 3 example verses
        example_rows = conn.execute(
            """SELECT a.book, a.chapter, a.verse,
                      v_mt.hebrew_text  AS hebrew_context,
                      v_lxx.greek_text  AS greek_context
               FROM hebrew_greek_alignment a
               LEFT JOIN verses_mt v_mt
                 ON v_mt.book = a.book AND v_mt.chapter = a.chapter AND v_mt.verse = a.verse
               LEFT JOIN verses_lxx v_lxx
                 ON v_lxx.book = a.book AND v_lxx.chapter = a.chapter AND v_lxx.verse = a.verse
               WHERE a.hebrew_strongs = ?
                 AND a.greek_word = ?
                 AND (a.greek_strongs = ? OR (a.greek_strongs IS NULL AND ? IS NULL))
               LIMIT 3""",
            (strongs, greek_word, greek_strongs_val, greek_strongs_val),
        ).fetchall()

        examples = [
            {
                "reference": f"{r['book']}.{r['chapter']}.{r['verse']}",
                "hebrew_context": r["hebrew_context"],
                "greek_context": r["greek_context"],
            }
            for r in example_rows
        ]

        translations.append(
            {
                "greek_word": greek_word,
                "greek_strongs": greek_strongs_val,
                "count": count,
                "percentage": percentage,
                "examples": examples,
            }
        )

    return {
        "hebrew_strongs": strongs,
        "hebrew_gloss": hebrew_gloss,
        "total_occurrences": total,
        "translations": translations,
    }


# ── concept_study ─────────────────────────────────────────────────────────────

def _study_compound(strongs_pair: str, conn: sqlite3.Connection, lang: str) -> dict:
    """Find verses where two Strong's numbers appear in adjacent word positions.

    strongs_pair is e.g. "H1121+H430".
    Returns a dict shaped like a word_study result but for the pair.
    """
    parts = [p.strip() for p in strongs_pair.split("+")]
    if len(parts) != 2:
        # Fallback: just study the first term
        return word_study(parts[0], conn, lang=lang, limit=10)

    s1, s2 = parts

    # Both must be in words_mt for the same verse, adjacent positions.
    rows = conn.execute(
        """SELECT w1.book, w1.chapter, w1.verse,
                  w1.hebrew_word AS word1, w2.hebrew_word AS word2,
                  w1.gloss_en AS gloss1_en, w1.gloss_pl AS gloss1_pl,
                  v.hebrew_text AS verse_text
           FROM words_mt w1
           JOIN words_mt w2
             ON  w2.book          = w1.book
             AND w2.chapter       = w1.chapter
             AND w2.verse         = w1.verse
             AND w2.word_position = w1.word_position + 1
           LEFT JOIN verses_mt v
             ON v.book = w1.book AND v.chapter = w1.chapter AND v.verse = w1.verse
           WHERE w1.strongs_number = ?
             AND w2.strongs_number = ?
           ORDER BY w1.book, w1.chapter, w1.verse
           LIMIT 10""",
        (s1, s2),
    ).fetchall()

    total_row = conn.execute(
        """SELECT COUNT(*) AS cnt
           FROM words_mt w1
           JOIN words_mt w2
             ON  w2.book          = w1.book
             AND w2.chapter       = w1.chapter
             AND w2.verse         = w1.verse
             AND w2.word_position = w1.word_position + 1
           WHERE w1.strongs_number = ?
             AND w2.strongs_number = ?""",
        (s1, s2),
    ).fetchone()
    total = total_row["cnt"] if total_row else 0

    gloss = _pick_gloss(rows[0], lang) if rows else None

    occurrences = [
        {
            "reference": {
                "book": r["book"],
                "chapter": r["chapter"],
                "verse": r["verse"],
            },
            "word": f"{r['word1']} {r['word2']}",
            "gloss": _pick_gloss(r, lang),
            "verse_text": r["verse_text"],
        }
        for r in rows
    ]

    return {
        "strongs": strongs_pair,
        "gloss": gloss,
        "total_occurrences": total,
        "occurrences": occurrences,
    }


def _study_compound_lxx(strongs_pair: str, conn: sqlite3.Connection, lang: str) -> dict:
    """Find LXX verses where two Greek Strong's appear in adjacent positions."""
    parts = [p.strip() for p in strongs_pair.split("+")]
    if len(parts) != 2:
        return word_study(parts[0], conn, lang=lang, limit=10)

    s1, s2 = parts

    rows = conn.execute(
        """SELECT w1.book, w1.chapter, w1.verse,
                  w1.greek_word AS word1, w2.greek_word AS word2,
                  w1.gloss_en AS gloss1_en, w1.gloss_pl AS gloss1_pl,
                  v.greek_text AS verse_text
           FROM words_lxx w1
           JOIN words_lxx w2
             ON  w2.book          = w1.book
             AND w2.chapter       = w1.chapter
             AND w2.verse         = w1.verse
             AND w2.word_position = w1.word_position + 1
           LEFT JOIN verses_lxx v
             ON v.book = w1.book AND v.chapter = w1.chapter AND v.verse = w1.verse
           WHERE w1.lxx_strongs_number = ?
             AND w2.lxx_strongs_number = ?
           ORDER BY w1.book, w1.chapter, w1.verse
           LIMIT 10""",
        (s1, s2),
    ).fetchall()

    total_row = conn.execute(
        """SELECT COUNT(*) AS cnt
           FROM words_lxx w1
           JOIN words_lxx w2
             ON  w2.book          = w1.book
             AND w2.chapter       = w1.chapter
             AND w2.verse         = w1.verse
             AND w2.word_position = w1.word_position + 1
           WHERE w1.lxx_strongs_number = ?
             AND w2.lxx_strongs_number = ?""",
        (s1, s2),
    ).fetchone()
    total = total_row["cnt"] if total_row else 0

    gloss = _pick_gloss(rows[0], lang) if rows else None

    occurrences = [
        {
            "reference": {
                "book": r["book"],
                "chapter": r["chapter"],
                "verse": r["verse"],
            },
            "word": f"{r['word1']} {r['word2']}",
            "gloss": _pick_gloss(r, lang),
            "verse_text": r["verse_text"],
        }
        for r in rows
    ]

    return {
        "strongs": strongs_pair,
        "gloss": gloss,
        "total_occurrences": total,
        "occurrences": occurrences,
    }


def concept_study(
    concept: str,
    conn: sqlite3.Connection,
    lang: str = "en",
) -> dict:
    """Aggregate word-study results for all Strong's numbers in a named concept.

    Args:
        concept:  Concept name as defined in data/seeds/concepts.json,
                  e.g. "divine_beings".
        conn:     Open SQLite connection with row_factory = sqlite3.Row.
        lang:     "en" or "pl" — controls gloss language preference.

    Returns:
        Dict with keys: concept, description, mt_results, lxx_results.
        Each element of mt_results / lxx_results has:
          strongs, gloss, occurrences (int count), top_verses (list of occurrence dicts).

    Raises:
        ValueError:  If *concept* is not found in concepts.json.
    """
    concepts = _load_concepts()

    if concept not in concepts:
        raise ValueError(f"Concept '{concept}' not found in concepts.json")

    entry = concepts[concept]
    mt_terms: list[str] = entry.get("mt_terms", [])
    lxx_terms: list[str] = entry.get("lxx_terms", [])

    def _build_entry(strongs_term: str, is_lxx: bool) -> dict:
        if "+" in strongs_term:
            if is_lxx:
                result = _study_compound_lxx(strongs_term, conn, lang)
            else:
                result = _study_compound(strongs_term, conn, lang)
        else:
            result = word_study(strongs_term, conn, lang=lang, limit=10)

        return {
            "strongs": result["strongs"],
            "gloss": result["gloss"],
            "occurrences": result["total_occurrences"],
            "top_verses": result["occurrences"],
        }

    mt_results = [_build_entry(t, is_lxx=False) for t in mt_terms]
    lxx_results = [_build_entry(t, is_lxx=True) for t in lxx_terms]

    return {
        "concept": concept,
        "description": entry.get("description", ""),
        "mt_results": mt_results,
        "lxx_results": lxx_results,
    }


# ── list_concepts ──────────────────────────────────────────────────────────────

def list_concepts() -> list[dict]:
    """Return all concept names and descriptions from data/seeds/concepts.json.

    Returns:
        List of dicts with keys: name, description.
    """
    concepts = _load_concepts()
    return [
        {"name": name, "description": data.get("description", "")}
        for name, data in concepts.items()
    ]
