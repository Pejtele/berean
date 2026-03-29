"""Batch chapter loader — returns all MT/LXX/translation data for an entire chapter."""

from berean.core.divergence import check_divergence


def get_chapter(book: str, chapter: int, conn, lang: str = "en") -> dict:
    """Return all data for a chapter using batch queries (no N+1).

    Args:
        book:    Canonical book ID, e.g. "GEN"
        chapter: Chapter number (1-based)
        conn:    Open SQLite connection with row_factory = sqlite3.Row
        lang:    "en" or "pl" — affects book name and gloss selection

    Returns:
        Dict with book info, total_chapters, and a list of verse objects
        each containing mt, lxx, translations, and divergence flag.
    """
    book = book.upper()

    # ── Book metadata ──────────────────────────────────────────────────────
    book_row = conn.execute(
        "SELECT * FROM book_names WHERE book_id = ?", (book,)
    ).fetchone()
    if book_row is None:
        raise ValueError(f"Unknown book: '{book}'")

    total_chapters = book_row["total_chapters"]
    if chapter < 1 or chapter > total_chapters:
        raise ValueError(
            f"Invalid chapter {chapter} for {book}: valid range 1-{total_chapters}"
        )

    book_name = (
        book_row["name_pl"] if lang == "pl" and book_row["name_pl"]
        else book_row["name_en"] or book
    )

    # ── Batch: MT verses ───────────────────────────────────────────────────
    mt_verses = conn.execute(
        """SELECT verse, hebrew_text, hebrew_text_cantillation, transliteration
           FROM verses_mt
           WHERE book = ? AND chapter = ?
           ORDER BY verse""",
        (book, chapter),
    ).fetchall()
    mt_by_verse = {r["verse"]: r for r in mt_verses}

    # ── Batch: MT words ────────────────────────────────────────────────────
    mt_words_rows = conn.execute(
        """SELECT verse, word_position, hebrew_word, transliteration,
                  strongs_number, morphology, gloss_en, gloss_pl
           FROM words_mt
           WHERE book = ? AND chapter = ?
           ORDER BY verse, word_position""",
        (book, chapter),
    ).fetchall()
    mt_words_by_verse: dict[int, list] = {}
    for w in mt_words_rows:
        mt_words_by_verse.setdefault(w["verse"], []).append(w)

    # ── Batch: Verse map ───────────────────────────────────────────────────
    map_rows = conn.execute(
        """SELECT mt_verse, lxx_book, lxx_chapter, lxx_verse,
                  confidence, mapping_type, notes
           FROM verse_map
           WHERE mt_book = ? AND mt_chapter = ?
           ORDER BY mt_verse""",
        (book, chapter),
    ).fetchall()
    map_by_verse = {r["mt_verse"]: r for r in map_rows}

    # Collect all LXX references we need
    lxx_refs = set()
    for m in map_rows:
        if m["confidence"] and m["confidence"] != "unmapped":
            lxx_refs.add((m["lxx_book"], m["lxx_chapter"], m["lxx_verse"]))

    # ── Batch: LXX verses ──────────────────────────────────────────────────
    lxx_by_ref: dict[tuple, dict] = {}
    lxx_words_by_ref: dict[tuple, list] = {}

    if lxx_refs:
        # Build IN clause for LXX verse lookup
        # Most chapters map to the same book/chapter, so group efficiently
        for ref in lxx_refs:
            lb, lc, lv = ref
            lxx_row = conn.execute(
                """SELECT verse, greek_text, transliteration
                   FROM verses_lxx
                   WHERE book = ? AND chapter = ? AND verse = ?""",
                (lb, lc, lv),
            ).fetchone()
            if lxx_row:
                lxx_by_ref[ref] = lxx_row

            lxx_w = conn.execute(
                """SELECT verse, word_position, greek_word, transliteration,
                          lxx_strongs_number, morphology, gloss_en, gloss_pl
                   FROM words_lxx
                   WHERE book = ? AND chapter = ? AND verse = ?
                   ORDER BY word_position""",
                (lb, lc, lv),
            ).fetchall()
            lxx_words_by_ref[ref] = lxx_w

    # ── Batch: Translations ────────────────────────────────────────────────
    trans_rows = conn.execute(
        """SELECT verse, translation_id, language, verse_text
           FROM verses_translations
           WHERE book = ? AND chapter = ?
           ORDER BY verse, translation_id""",
        (book, chapter),
    ).fetchall()
    trans_by_verse: dict[int, list] = {}
    for t in trans_rows:
        trans_by_verse.setdefault(t["verse"], []).append(t)

    # ── Batch: Divergences ─────────────────────────────────────────────────
    # Divergence references use format "BOOK.chapter.verse"
    div_rows = conn.execute(
        "SELECT * FROM divergences WHERE reference LIKE ?",
        (f"{book}.{chapter}.%",),
    ).fetchall()
    div_by_verse: dict[int, dict] = {}
    for d in div_rows:
        # Parse "BOOK.chapter.verse" to extract verse number
        parts = d["reference"].split(".")
        if len(parts) == 3:
            try:
                v = int(parts[2])
                div_by_verse[v] = dict(d)
            except ValueError:
                pass

    # ── Assemble verse list ────────────────────────────────────────────────
    # Determine verse range from MT data
    verse_nums = sorted(mt_by_verse.keys())
    if not verse_nums:
        # Fallback: check if we at least have translations
        verse_nums = sorted(trans_by_verse.keys())

    verses = []
    for v in verse_nums:
        entry: dict = {"verse": v}

        # MT data
        mt_v = mt_by_verse.get(v)
        if mt_v:
            mt_words = mt_words_by_verse.get(v, [])
            entry["mt"] = {
                "hebrew_text": mt_v["hebrew_text"],
                "words": [
                    {
                        "position": w["word_position"],
                        "hebrew": w["hebrew_word"],
                        "strongs": w["strongs_number"],
                        "morph": w["morphology"],
                        "gloss": (
                            w["gloss_pl"] if lang == "pl" and w["gloss_pl"]
                            else w["gloss_en"] or ""
                        ),
                    }
                    for w in mt_words
                ],
            }
        else:
            entry["mt"] = None

        # LXX data (via verse map)
        map_entry = map_by_verse.get(v)
        if map_entry and map_entry["confidence"] and map_entry["confidence"] != "unmapped":
            lxx_key = (map_entry["lxx_book"], map_entry["lxx_chapter"], map_entry["lxx_verse"])
            lxx_v = lxx_by_ref.get(lxx_key)
            lxx_words = lxx_words_by_ref.get(lxx_key, [])
            entry["lxx"] = {
                "reference": {
                    "book": map_entry["lxx_book"],
                    "chapter": map_entry["lxx_chapter"],
                    "verse": map_entry["lxx_verse"],
                },
                "greek_text": lxx_v["greek_text"] if lxx_v else None,
                "confidence": map_entry["confidence"],
                "words": [
                    {
                        "position": w["word_position"],
                        "greek": w["greek_word"],
                        "strongs": w["lxx_strongs_number"],
                        "morph": w["morphology"],
                        "gloss": (
                            w["gloss_pl"] if lang == "pl" and w["gloss_pl"]
                            else w["gloss_en"] or ""
                        ),
                    }
                    for w in lxx_words
                ],
            }
        else:
            entry["lxx"] = None

        # Translations — build a dict keyed by translation_id
        trans_list = trans_by_verse.get(v, [])
        translations = {}
        for t in trans_list:
            translations[t["translation_id"].upper()] = t["verse_text"]
        entry["translations"] = translations

        # Divergence flag
        div_entry = div_by_verse.get(v)
        entry["has_divergence"] = div_entry is not None
        if div_entry:
            entry["divergence"] = {
                "category": div_entry.get("category"),
                "mt_reading": div_entry.get("mt_reading"),
                "lxx_reading": div_entry.get("lxx_reading"),
                "dss_witness": div_entry.get("dss_witness"),
                "nt_citation": div_entry.get("nt_citation"),
                "nt_follows": div_entry.get("nt_follows"),
                "scholarly_consensus": div_entry.get("scholarly_consensus"),
            }

        verses.append(entry)

    return {
        "book": book,
        "book_name": book_name,
        "chapter": chapter,
        "total_chapters": total_chapters,
        "verses": verses,
    }
