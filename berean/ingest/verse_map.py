"""
berean/ingest/verse_map.py — Automated MT↔LXX verse alignment engine.

Builds the verse_map table through three sequential passes:

  Pass 1 — Identity mappings
    Verses that share the same book/chapter/verse reference in both MT and LXX
    are the simplest case. The vast majority of the OT (Genesis through Malachi,
    excluding Psalms and a few other books) is identical in versification.

  Pass 2 — Systematic offsets (Psalms)
    The Greek Psalter (LXX) differs from the Hebrew Psalter (MT) in chapter
    numbering. The primary cause is that LXX Psalm 9 combines what MT splits into
    Psalms 9 and 10, which shifts all subsequent psalm numbers by -1 until LXX
    reverses the offset by splitting what MT presents as single psalms (114-115,
    116, 147). Only the large "simple" ranges are handled here (MT 11-113 and
    MT 117-146 → LXX chapter - 1, same verse). The merge/split boundary psalms
    are left unmapped for Phase 1 and will be addressed by manual overrides.

  Pass 3 — Manual overrides
    An optional JSON file provides hand-curated corrections for any mapping,
    including the merge/split psalms and any other edge cases. These take the
    highest priority and overwrite whatever Pass 1 or 2 inserted.

After all three passes, any MT verse still absent from verse_map is inserted as
"unmapped" so every MT verse has exactly one row in verse_map.

The function is idempotent: it deletes all existing verse_map rows at the start
of each run, so calling it twice yields the same result as calling it once.
"""

import json
import sqlite3
from pathlib import Path
from typing import Optional, Tuple


# ---------------------------------------------------------------------------
# Psalm chapter-level offset rules
# ---------------------------------------------------------------------------

# MT psalms in these inclusive ranges map to LXX by subtracting 1 from the
# chapter number and keeping the verse number unchanged.
#
# Background:
#   LXX Ps 9 = MT Ps 9 + 10 (combined)
#   This pushes LXX numbering behind MT by 1 for MT Ps 11-113.
#
#   LXX Ps 113 = MT Ps 114 + 115 (combined)
#   LXX Ps 114 = MT Ps 116:1-9
#   LXX Ps 115 = MT Ps 116:10-19
#   These two splits cancel the deficit for MT Ps 117-146 (still -1 offset).
#
#   LXX Ps 146 = MT Ps 147:1-11
#   LXX Ps 147 = MT Ps 147:12-20
#   Another split that would restore parity, but MT Ps 148-150 map identically
#   so they are already caught by the identity pass.
#
# Phase 1 implements only the two large "simple" ranges:

PSALM_SIMPLE_OFFSET_RANGES = [
    (11, 113),   # MT Ps 11–113  →  LXX chapter - 1
    (117, 146),  # MT Ps 117–146 →  LXX chapter - 1
]

# These are the "boundary" psalm ranges whose verse mapping is non-trivial
# (chapter merges or splits). They are intentionally left unmapped here so
# manual overrides can handle them precisely.
PSALM_MERGE_SPLIT_CHAPTERS = set(range(9, 11)) | {114, 115, 116, 147}


def psalm_mt_to_lxx(mt_chapter: int, mt_verse: int) -> Optional[Tuple[int, int]]:
    """
    Map an MT Psalm chapter/verse to the expected LXX chapter/verse.

    Returns (lxx_chapter, lxx_verse) for simple-offset psalms, or None when
    the chapter is in a merge/split zone that requires manual overrides.

    MT Ps 1–8 and 148–150 are identical in both traditions and are handled by
    the identity pass, so they should not reach this function; but returning
    None for them is safe.
    """
    for range_start, range_end in PSALM_SIMPLE_OFFSET_RANGES:
        if range_start <= mt_chapter <= range_end:
            # Simple -1 chapter offset; verse numbers are directly comparable
            # within these ranges (superscription verse-0 nuances deferred).
            return (mt_chapter - 1, mt_verse)

    # Merge/split boundary psalms — cannot be resolved algorithmically in Phase 1
    return None


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def build_verse_map(
    conn: sqlite3.Connection,
    overrides_path: Optional[Path] = None,
) -> None:
    """
    Populate the verse_map table for the given database connection.

    Parameters
    ----------
    conn:
        An open SQLite connection with the Berean schema already created.
        Must use sqlite3.Row as row_factory (the standard Berean convention).
    overrides_path:
        Optional path to a JSON file containing hand-curated mapping overrides.
        The file must contain a JSON array of objects, each with the keys:
          mt_book, mt_chapter, mt_verse,
          lxx_book, lxx_chapter, lxx_verse,
          confidence, mapping_type, notes  (notes is optional)
    """
    cur = conn.cursor()

    # ── Idempotent reset ──────────────────────────────────────────────────────
    # Delete everything so that re-running this function produces a clean slate.
    cur.execute("DELETE FROM verse_map")

    # Track which MT verses have been mapped so we can avoid duplicating rows
    # and so we know what remains for the "unmapped" fallback pass at the end.
    # Key: (book, chapter, verse); value: True when inserted.
    mapped: set = set()

    # ── Pass 1: Identity mappings ─────────────────────────────────────────────
    # Find every MT verse that has an exact counterpart in verses_lxx
    # (same book abbreviation, same chapter, same verse number).
    identity_rows = cur.execute("""
        SELECT mt.book, mt.chapter, mt.verse
        FROM   verses_mt  AS mt
        JOIN   verses_lxx AS lxx
               ON  mt.book    = lxx.book
               AND mt.chapter = lxx.chapter
               AND mt.verse   = lxx.verse
    """).fetchall()

    identity_inserts = [
        (row["book"], row["chapter"], row["verse"],
         row["book"], row["chapter"], row["verse"],
         "certain", "identity", None)
        for row in identity_rows
    ]

    cur.executemany("""
        INSERT INTO verse_map
            (mt_book, mt_chapter, mt_verse,
             lxx_book, lxx_chapter, lxx_verse,
             confidence, mapping_type, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, identity_inserts)

    for row in identity_rows:
        mapped.add((row["book"], row["chapter"], row["verse"]))

    # ── Pass 2: Systematic offsets (Psalms) ───────────────────────────────────
    # Fetch all MT Psalm verses that were not resolved by identity.
    unmapped_psalms = cur.execute("""
        SELECT book, chapter, verse
        FROM   verses_mt
        WHERE  book = 'PSA'
    """).fetchall()

    offset_inserts = []
    for row in unmapped_psalms:
        key = (row["book"], row["chapter"], row["verse"])
        if key in mapped:
            continue  # already handled by identity pass

        result = psalm_mt_to_lxx(row["chapter"], row["verse"])
        if result is None:
            # Merge/split boundary — leave for manual overrides or unmapped pass
            continue

        lxx_chapter, lxx_verse = result

        # Only insert if the target LXX verse actually exists in the database.
        # This prevents phantom mappings when the LXX data is incomplete.
        lxx_exists = cur.execute("""
            SELECT 1 FROM verses_lxx
            WHERE book = 'PSA'
              AND chapter = ?
              AND verse   = ?
        """, (lxx_chapter, lxx_verse)).fetchone()

        if lxx_exists:
            offset_inserts.append((
                row["book"], row["chapter"], row["verse"],
                "PSA", lxx_chapter, lxx_verse,
                "certain", "systematic_offset",
                "Psalm chapter numbering offset (LXX Ps 9 combines MT Ps 9-10)"
            ))
            mapped.add(key)
        else:
            # Many LXX psalms have a superscription counted as verse 1, which
            # shifts all subsequent verse numbers by +1 relative to MT. Try the
            # +1 verse variant when the exact verse isn't found.
            lxx_verse_shifted = lxx_verse + 1
            lxx_exists_shifted = cur.execute("""
                SELECT 1 FROM verses_lxx
                WHERE book = 'PSA'
                  AND chapter = ?
                  AND verse   = ?
            """, (lxx_chapter, lxx_verse_shifted)).fetchone()

            if lxx_exists_shifted:
                offset_inserts.append((
                    row["book"], row["chapter"], row["verse"],
                    "PSA", lxx_chapter, lxx_verse_shifted,
                    "certain", "systematic_offset",
                    "Psalm chapter offset + superscription verse shift"
                ))
                mapped.add(key)

    cur.executemany("""
        INSERT INTO verse_map
            (mt_book, mt_chapter, mt_verse,
             lxx_book, lxx_chapter, lxx_verse,
             confidence, mapping_type, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, offset_inserts)

    # ── Pass 3: Manual overrides ──────────────────────────────────────────────
    # Load from JSON file if provided. Uses INSERT OR REPLACE so that any row
    # from passes 1 or 2 is overwritten when the override targets the same MT key.
    if overrides_path is not None:
        with open(overrides_path, "r", encoding="utf-8") as fh:
            overrides = json.load(fh)

        for entry in overrides:
            mt_key = (entry["mt_book"], entry["mt_chapter"], entry["mt_verse"])

            # Remove the existing row for this MT reference (if any) so the
            # INSERT below creates a fresh entry rather than violating UNIQUE.
            cur.execute("""
                DELETE FROM verse_map
                WHERE  mt_book    = ?
                  AND  mt_chapter = ?
                  AND  mt_verse   = ?
            """, mt_key)

            cur.execute("""
                INSERT INTO verse_map
                    (mt_book, mt_chapter, mt_verse,
                     lxx_book, lxx_chapter, lxx_verse,
                     confidence, mapping_type, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                entry["mt_book"],    entry["mt_chapter"],  entry["mt_verse"],
                entry["lxx_book"],   entry["lxx_chapter"], entry["lxx_verse"],
                entry["confidence"], entry["mapping_type"],
                entry.get("notes"),
            ))

            mapped.add(mt_key)

    # ── Unmapped remainder ────────────────────────────────────────────────────
    # Every MT verse not yet in verse_map gets an "unmapped" row.
    # We use the MT reference itself as the best-guess LXX coordinates since
    # there is no reliable algorithmic mapping for these verses.
    all_mt = cur.execute(
        "SELECT book, chapter, verse FROM verses_mt"
    ).fetchall()

    unmapped_inserts = []
    for row in all_mt:
        key = (row["book"], row["chapter"], row["verse"])
        if key not in mapped:
            unmapped_inserts.append((
                row["book"], row["chapter"], row["verse"],
                row["book"], row["chapter"], row["verse"],
                "unmapped", "identity", None
            ))

    cur.executemany("""
        INSERT INTO verse_map
            (mt_book, mt_chapter, mt_verse,
             lxx_book, lxx_chapter, lxx_verse,
             confidence, mapping_type, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, unmapped_inserts)

    conn.commit()

    # ── Statistics ────────────────────────────────────────────────────────────
    stats = cur.execute("""
        SELECT mapping_type, confidence, COUNT(*) AS n
        FROM   verse_map
        GROUP  BY mapping_type, confidence
        ORDER  BY mapping_type, confidence
    """).fetchall()

    total = cur.execute("SELECT COUNT(*) FROM verse_map").fetchone()[0]
    print(f"verse_map built: {total} rows")
    for s in stats:
        print(f"  {s['mapping_type']:20s}  {s['confidence']:10s}  {s['n']}")
