"""Parallel MT/LXX verse lookup — the primary research query of the Berean tool."""

from berean.core.reference import parse_reference
from berean.core.divergence import check_divergence


def parallel_lookup(reference: str, conn, lang: str = "en") -> dict:
    """Return a combined MT/LXX/translation view for a single verse.

    Args:
        reference: Any supported reference string, e.g. "Deut 32:8", "DEU.32.8"
        conn:      Open SQLite connection with row_factory = sqlite3.Row
        lang:      Display language hint — "en" or "pl".  All data is returned
                   regardless; the lang affects which book_name field is used.

    Returns:
        Dict with keys: reference, mt, lxx (or None), translations, divergence (or None).
        If the verse has no verse_map entry at all, lxx is None and "unmapped_note"
        is added to the top-level dict.
    """
    # ── 1. Parse reference (take only the first verse of any range) ──────────
    parsed = parse_reference(reference, conn)
    book, chapter, verse = parsed[0]

    # ── 2. Book name lookup ───────────────────────────────────────────────────
    book_row = conn.execute(
        "SELECT * FROM book_names WHERE book_id = ?", (book,)
    ).fetchone()

    if lang == "pl" and book_row and book_row["name_pl"]:
        book_name = book_row["name_pl"]
    else:
        book_name = book_row["name_en"] if book_row else book

    result: dict = {
        "reference": {
            "book": book,
            "book_name": book_name,
            "chapter": chapter,
            "verse": verse,
        }
    }

    # ── 3. MT verse + words ───────────────────────────────────────────────────
    mt_row = conn.execute(
        "SELECT * FROM verses_mt WHERE book = ? AND chapter = ? AND verse = ?",
        (book, chapter, verse),
    ).fetchone()

    if mt_row is not None:
        mt_word_rows = conn.execute(
            """SELECT * FROM words_mt
               WHERE book = ? AND chapter = ? AND verse = ?
               ORDER BY word_position""",
            (book, chapter, verse),
        ).fetchall()

        result["mt"] = {
            "hebrew": mt_row["hebrew_text"],
            "hebrew_cantillation": mt_row["hebrew_text_cantillation"],
            "transliteration": mt_row["transliteration"],
            "words": [
                {
                    "position": w["word_position"],
                    "hebrew": w["hebrew_word"],
                    "strongs": w["strongs_number"],
                    "morph": w["morphology"],
                    "gloss": w["gloss_en"] if lang != "pl" or not w["gloss_pl"] else w["gloss_pl"],
                }
                for w in mt_word_rows
            ],
        }
    else:
        result["mt"] = None

    # ── 4. Verse map lookup ───────────────────────────────────────────────────
    map_row = conn.execute(
        """SELECT * FROM verse_map
           WHERE mt_book = ? AND mt_chapter = ? AND mt_verse = ?""",
        (book, chapter, verse),
    ).fetchone()

    if map_row is None:
        # No mapping entry at all — LXX correspondence unknown
        result["lxx"] = None
        result["unmapped_note"] = (
            f"No verse_map entry for {book} {chapter}:{verse}. "
            "LXX correspondence is unknown or the verse may not exist in the LXX."
        )
    elif map_row["confidence"] == "unmapped":
        result["lxx"] = None
        result["unmapped_note"] = (
            map_row["notes"]
            if map_row["notes"]
            else f"{book} {chapter}:{verse} is marked as unmapped in the LXX."
        )
    else:
        # ── 5. LXX verse + words ─────────────────────────────────────────────
        lxx_book = map_row["lxx_book"]
        lxx_chapter = map_row["lxx_chapter"]
        lxx_verse = map_row["lxx_verse"]

        lxx_row = conn.execute(
            "SELECT * FROM verses_lxx WHERE book = ? AND chapter = ? AND verse = ?",
            (lxx_book, lxx_chapter, lxx_verse),
        ).fetchone()

        lxx_word_rows = conn.execute(
            """SELECT * FROM words_lxx
               WHERE book = ? AND chapter = ? AND verse = ?
               ORDER BY word_position""",
            (lxx_book, lxx_chapter, lxx_verse),
        ).fetchall()

        result["lxx"] = {
            "reference": {
                "book": lxx_book,
                "chapter": lxx_chapter,
                "verse": lxx_verse,
            },
            "confidence": map_row["confidence"],
            "greek": lxx_row["greek_text"] if lxx_row else None,
            "transliteration": lxx_row["transliteration"] if lxx_row else None,
            "words": [
                {
                    "position": w["word_position"],
                    "greek": w["greek_word"],
                    "strongs": w["lxx_strongs_number"],
                    "morph": w["morphology"],
                    "gloss": w["gloss_en"] if lang != "pl" or not w["gloss_pl"] else w["gloss_pl"],
                }
                for w in lxx_word_rows
            ],
        }

    # ── 6. Translations ───────────────────────────────────────────────────────
    trans_rows = conn.execute(
        """SELECT * FROM verses_translations
           WHERE book = ? AND chapter = ? AND verse = ?
           ORDER BY translation_id""",
        (book, chapter, verse),
    ).fetchall()

    result["translations"] = [
        {
            "id": t["translation_id"],
            "language": t["language"],
            "text": t["verse_text"],
        }
        for t in trans_rows
    ]

    # ── 7. Divergence ─────────────────────────────────────────────────────────
    canonical_ref = f"{book}.{chapter}.{verse}"
    result["divergence"] = check_divergence(canonical_ref, conn)

    return result
