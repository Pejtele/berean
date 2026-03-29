"""
berean/core/reference.py — Bible reference parser.

Accepts flexible human-readable Bible references (English, Polish, abbreviations,
verse ranges) and resolves them to canonical (book_id, chapter, verse) tuples.

Supported input formats:
  - "Genesis 1:1"           — English full name
  - "Gen 1:1"               — English abbreviation
  - "Księga Rodzaju 1:1"    — Polish full name
  - "Rdz 1:1"               — Polish abbreviation
  - "1 Samuel 17:4"         — Numbered book with full name
  - "1Sam 17:4"             — Numbered book with abbreviation
  - "Gen 1:1-3"             — Verse range (returns multiple tuples)
  - "genesis 1:1"           — Case-insensitive
  - "DEU.32.8"              — Canonical dot-separated format (book_id.chapter.verse)

All lookups are case-insensitive. The function queries the book_names table in the
SQLite database that was populated by berean/ingest/book_names.py.
"""

import re
import sqlite3


def parse_reference(ref_string: str, conn: sqlite3.Connection) -> list[tuple[str, int, int]]:
    """
    Parse a Bible reference string and return a list of (book_id, chapter, verse) tuples.

    A verse range like "Gen 1:1-3" expands to three tuples:
        [("GEN", 1, 1), ("GEN", 1, 2), ("GEN", 1, 3)]

    A single verse like "Gen 1:1" returns a one-element list:
        [("GEN", 1, 1)]

    Args:
        ref_string: The human-readable reference to parse.
        conn:       An open sqlite3.Connection with the book_names table loaded.

    Returns:
        A list of (book_id, chapter, verse) tuples — always at least one element.

    Raises:
        ValueError: If the book cannot be found, the chapter exceeds the book's
                    total chapter count, or the string cannot be parsed at all.
    """
    # ── Step 0: Sanitize input ───────────────────────────────────────────────
    ref_string = ref_string.strip()
    if not ref_string:
        raise ValueError("Empty reference string.")

    # ── Step 1: Try canonical dot-separated format first ─────────────────────
    # Format: BOOK_ID.CHAPTER.VERSE  e.g. "DEU.32.8"
    # This is an exact internal format used by this application, so book_id
    # must already be upper-case and valid. We match it before doing any
    # fuzzy name resolution.
    canonical_match = re.match(r'^([A-Z0-9]+)\.(\d+)\.(\d+)$', ref_string)
    if canonical_match:
        book_id  = canonical_match.group(1)
        chapter  = int(canonical_match.group(2))
        verse    = int(canonical_match.group(3))

        # Verify the book_id exists and chapter is in range.
        row = _lookup_book_by_id(conn, book_id)
        if row is None:
            raise ValueError(f"Unknown book identifier: '{book_id}'")
        _validate_chapter(book_id, chapter, row["total_chapters"])
        return [(book_id, chapter, verse)]

    # ── Step 2: Split into book-name part and chapter:verse part ─────────────
    # We look for the chapter:verse pattern at the END of the string.
    # Examples:
    #   "Genesis 1:1"       → book="Genesis",        chapter=1, verse_start=1, verse_end=None
    #   "Gen 1:1-3"         → book="Gen",             chapter=1, verse_start=1, verse_end=3
    #   "1 Samuel 17:4"     → book="1 Samuel",        chapter=17, verse_start=4, verse_end=None
    #   "Księga Rodzaju 1:1"→ book="Księga Rodzaju",  chapter=1, verse_start=1, verse_end=None
    #
    # The regex captures: chapter, verse_start, and optional verse_end (for ranges).
    cv_pattern = re.compile(r'^(.*?)\s+(\d+):(\d+)(?:-(\d+))?\s*$')
    cv_match = cv_pattern.match(ref_string)
    if not cv_match:
        raise ValueError(
            f"Cannot parse reference '{ref_string}'. "
            "Expected format: 'BookName chapter:verse' or 'BookName chapter:verse_start-verse_end'."
        )

    raw_book_name = cv_match.group(1).strip()   # e.g. "Genesis" or "1 Samuel"
    chapter       = int(cv_match.group(2))
    verse_start   = int(cv_match.group(3))
    verse_end_str = cv_match.group(4)            # None when no range given
    verse_end     = int(verse_end_str) if verse_end_str is not None else verse_start

    # Sanity-check the verse range ordering.
    if verse_end < verse_start:
        raise ValueError(
            f"Invalid verse range: {verse_start}-{verse_end} (end must be >= start)."
        )

    # ── Step 3: Resolve the book name to a book_id ───────────────────────────
    row = _lookup_book_by_name(conn, raw_book_name)
    if row is None:
        raise ValueError(f"Unknown book: '{raw_book_name}'")

    book_id = row["book_id"]

    # ── Step 4: Validate chapter number ──────────────────────────────────────
    _validate_chapter(book_id, chapter, row["total_chapters"])

    # ── Step 5: Expand verse range into individual tuples ────────────────────
    # If input was "Gen 1:1-3", return [(GEN,1,1),(GEN,1,2),(GEN,1,3)].
    # If input was "Gen 1:5",   return [(GEN,1,5)].
    return [(book_id, chapter, v) for v in range(verse_start, verse_end + 1)]


# ── Private helpers ──────────────────────────────────────────────────────────

def _lookup_book_by_id(conn: sqlite3.Connection, book_id: str):
    """
    Fetch a book_names row by its exact book_id (case-insensitive).

    Returns the sqlite3.Row or None if not found.
    """
    return conn.execute(
        "SELECT * FROM book_names WHERE LOWER(book_id) = LOWER(?)",
        (book_id,)
    ).fetchone()


def _lookup_book_by_name(conn: sqlite3.Connection, name: str):
    """
    Find a book_names row by matching the input string against any of the
    human-readable name / abbreviation columns, in this priority order:

      1. book_id   — canonical ID like "GEN", "1SA"
      2. name_en   — English full name: "Genesis", "1 Samuel"
      3. name_pl   — Polish full name:  "Księga Rodzaju"
      4. abbrev_en — English abbrev:    "Gen", "1Sam"
      5. abbrev_pl — Polish abbrev:     "Rdz", "1Sm"

    All comparisons are case-insensitive via LOWER() in SQL.
    Returns the first matching sqlite3.Row, or None if nothing matches.
    """
    row = conn.execute(
        """
        SELECT * FROM book_names
        WHERE  LOWER(book_id)   = LOWER(:name)
            OR LOWER(name_en)   = LOWER(:name)
            OR LOWER(name_pl)   = LOWER(:name)
            OR LOWER(abbrev_en) = LOWER(:name)
            OR LOWER(abbrev_pl) = LOWER(:name)
        LIMIT 1
        """,
        {"name": name}
    ).fetchone()
    return row


def _validate_chapter(book_id: str, chapter: int, total_chapters: int) -> None:
    """
    Raise ValueError if *chapter* is out of range for the given book.

    Args:
        book_id:        The resolved book identifier (used only in the error message).
        chapter:        The chapter number provided by the user.
        total_chapters: Maximum valid chapter for this book (from book_names table).

    Raises:
        ValueError: If chapter < 1 or chapter > total_chapters.
    """
    if chapter < 1 or chapter > total_chapters:
        raise ValueError(
            f"Invalid chapter {chapter} for book '{book_id}': "
            f"valid range is 1–{total_chapters}."
        )
