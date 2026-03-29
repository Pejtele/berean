"""
berean/ingest/catss.py -- CATSS .par file parser and ingestion logic.

Parses the CCAT/CATSS parallel Hebrew-Greek alignment files into the Berean
``hebrew_greek_alignment`` table. Each .par file encodes word-level alignment
between the Masoretic Text (Hebrew) and the Septuagint (Greek) using Betacode
transliteration.

File format summary
-------------------
- Verse headers: ``BookName chapter:verse`` (e.g. ``Gen 1:1``)
- Alignment rows: Hebrew TAB Greek
- Empty lines between verses (skipped)
- Lines ending with ``#`` are continuation lines -- strip ``#``, join with next
- Hebrew column may have column-b annotations after ``=``
  (e.g. ``MQWM =?MQWH``) -- strip from first ``=`` that is followed by a
  non-pipe character, store in notes
- Special markers: ``---`` (absent), ``--+`` (added), ``{...}`` or ``~``
  (transposition), ``^^^`` (equivalent elsewhere)

Public API
----------
- ``parse_par_file(par_path)``        -- parse a single .par file
- ``parse_all_par_files(catss_dir)``  -- parse all .par files in a directory
- ``ingest_catss(conn, sources_dir, dry_run=False)`` -- main entry point
"""

import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Optional

from berean.ingest.betacode import (
    greek_betacode_to_unicode,
    hebrew_betacode_to_unicode,
)

# ---------------------------------------------------------------------------
# Book name mapping: CATSS verse-header names -> Berean canonical IDs
# ---------------------------------------------------------------------------
# Discovered by scanning all .par files in the CATSS parallel data.
# Books mapping to None are silently skipped (deuterocanonical or
# alternate-tradition texts not in the MT/LXX canonical canon).

CATSS_BOOK_MAP: dict[str, Optional[str]] = {
    # Torah
    "Gen": "GEN",
    "Exod": "EXO",
    "Lev": "LEV",
    "Num": "NUM",
    "Deut": "DEU",
    # Former Prophets
    "JoshB": "JOS",
    "JoshA": None,          # alternate Joshua tradition -- skip
    "JudgB": "JDG",
    "JudgA": None,          # alternate Judges tradition -- skip
    "Ruth": "RUT",
    "1Sam/K": "1SA",
    "2Sam/K": "2SA",
    "1/3Kgs": "1KI",
    "2/4Kgs": "2KI",
    # Writings / History
    "1Chr": "1CH",
    "2Chr": "2CH",
    "1Esdr": None,          # 1 Esdras (deuterocanonical) -- skip
    "Ezr": "EZR",
    "Neh": "NEH",
    "Esth": "EST",
    "Job": "JOB",
    "Ps": "PSA",
    "Prov": "PRO",
    "Qoh": "ECC",
    "Song": "SNG",
    # Latter Prophets
    "Isa": "ISA",
    "Jer": "JER",
    "Lam": "LAM",
    "Ezek": "EZK",
    "DanTh": "DAN",         # Theodotion Daniel -- canonical
    "Dan": None,             # OG Daniel -- skip
    # Minor Prophets
    "Hos": "HOS",
    "Joel": "JOL",
    "Amos": "AMO",
    "Jonah": "JON",
    "Mic": "MIC",
    "Nah": "NAM",
    "Hab": "HAB",
    "Zeph": "ZEP",
    "Hag": "HAG",
    "Zech": "ZEC",
    "Mal": "MAL",
    # Deuterocanonical -- skip
    "Sir": None,
    "Bar": None,
    "Ps151": None,
    # Names from the original spec that don't appear in real files but kept
    # for safety in case other CATSS distributions use them:
    "Obad": "OBA",
    "1Sam": "1SA",
    "2Sam": "2SA",
    "1Kings": "1KI",
    "2Kings": "2KI",
    "1Chron": "1CH",
    "2Chron": "2CH",
    "1Esd": None,
    "2Esd": "EZR",
    "Cant": "SNG",
    "DanOG": None,
    "Tob": None,
    "Jdt": None,
    "Wis": None,
    "EpJer": None,
    "Sus": None,
    "Bel": None,
    "1Mac": None,
    "2Mac": None,
    "3Mac": None,
    "4Mac": None,
    "PsSol": None,
    "Odes": None,
}

# Regex for verse headers. Captures book name, chapter, and verse.
# Handles normal format "Gen 1:1" and also single-number format "Ps151 1".
_VERSE_HEADER_RE = re.compile(r"^(\S+)\s+(\d+):(\d+)\s*$")
_VERSE_HEADER_SIMPLE_RE = re.compile(r"^(\S+)\s+(\d+)\s*$")

# Regex to detect column-b annotation in Hebrew column.
# The ``=`` in Greek Betacode is a circumflex diacritic (e.g. ``A)RXH=|``),
# so we only strip ``=`` in the Hebrew column (left side of TAB).
# We match ``=`` that is NOT followed by ``|`` (which would be Greek circumflex
# bleeding), and capture everything from there to end.  In the Hebrew column,
# ``=`` always introduces a column-b annotation.
_COLUMN_B_RE = re.compile(r"\s*=(.+)$")

# Dagesh-bearing consonant codepoints (bet, kaf, pe in Unicode)
_DAGESH_CANDIDATES = frozenset("\u05D1\u05DB\u05DA\u05E4\u05E3")
# U+05D1 = bet, U+05DB = kaf, U+05DA = final kaf, U+05E4 = pe, U+05E3 = final pe

# Hebrew niqqud + cantillation stripping for Strong's matching
_HEBREW_STRIP_RE = re.compile(
    r"[\u0591-\u05AF\u05B0-\u05BD\u05BF\u05C1-\u05C2\u05C4-\u05C7\u05BC]"
)


# ---------------------------------------------------------------------------
# Alignment type classification
# ---------------------------------------------------------------------------

def _classify_alignment(raw_heb: str, raw_grk: str) -> str:
    """
    Determine alignment type from the raw (pre-conversion) Hebrew and Greek.

    Returns one of:
      - "minus_greek"   : Hebrew ``---`` (word absent in Greek)
      - "plus_greek"    : Hebrew ``--+`` (word added in Greek / absent in Hebrew)
      - "transposition" : ``{...}`` or ``~`` in either column
      - "equivalent"    : default
    """
    heb_stripped = raw_heb.strip()
    grk_stripped = raw_grk.strip()

    # Check Greek column for --- (absent in Greek)
    if grk_stripped == "---" or grk_stripped.startswith("---"):
        return "minus_greek"

    # Check Hebrew column for --- (absent in Hebrew = plus in Greek)
    if heb_stripped.startswith("---"):
        return "minus_greek"

    # Check Hebrew column for --+ (added in Greek / absent in Hebrew)
    if heb_stripped.startswith("--+"):
        return "plus_greek"

    # Check Greek column for --+ (added word)
    if grk_stripped.startswith("--+"):
        return "plus_greek"

    # Transposition markers
    if "{" in raw_heb or "{" in raw_grk or "~" in raw_heb or "~" in raw_grk:
        return "transposition"

    # ^^^ = equivalent elsewhere
    if "^^^" in heb_stripped or "^^^" in grk_stripped:
        return "transposition"

    return "equivalent"


# ---------------------------------------------------------------------------
# Hebrew column pre-processing
# ---------------------------------------------------------------------------

def _preprocess_hebrew(raw: str) -> tuple[str, str]:
    """
    Pre-process the Hebrew column before Betacode conversion.

    Returns (cleaned_betacode, notes_string).

    Steps:
      1. Strip column-b annotations (everything after first ``=`` that is a
         column-b marker, not a Greek circumflex).
      2. Strip special markers (--+, ^, '', etc.) leaving the Betacode word.
      3. Strip leading/trailing whitespace.
    """
    notes = ""
    text = raw.strip()

    # Extract column-b annotation.  In the Hebrew column, = always introduces
    # a column-b note (e.g. "MQWM =?MQWH" or "W/H/NX$ =v").
    # We split on the FIRST space-= pattern.
    colb_match = _COLUMN_B_RE.search(text)
    if colb_match:
        notes = colb_match.group(1).strip()
        text = text[: colb_match.start()].strip()

    # Strip --+ prefix and any trailing '' markers
    text = text.replace("''", "").strip()
    if text.startswith("--+"):
        text = text[3:].strip()
    if text.startswith("---+"):
        text = text[4:].strip()
    if text.startswith("---"):
        text = text[3:].strip()

    # Strip caret markers used for transposition notation
    text = text.replace("^", "").strip()

    # Strip {...} transposition markers
    text = re.sub(r"\{[^}]*\}", "", text).strip()

    # Strip cross-reference markers like [cc35.1], [38.13], <1.7>, <nu1.1>
    text = re.sub(r"\[.*?\]", "", text).strip()
    text = re.sub(r"<.*?>", "", text).strip()

    return text, notes


def _preprocess_greek(raw: str) -> str:
    """
    Pre-process the Greek column before Betacode conversion.

    Strips special markers, transposition notation, and cross-references.
    """
    text = raw.strip()

    # Strip {...} and {..^...} transposition markers
    text = re.sub(r"\{[^}]*\}", "", text).strip()

    # Strip cross-reference markers
    text = re.sub(r"\[.*?\]", "", text).strip()
    text = re.sub(r"<.*?>", "", text).strip()

    # Strip caret markers
    text = text.replace("^", "").strip()

    # Strip {d} and {d?} difference markers
    text = re.sub(r"\{[^}]*\}", "", text).strip()

    return text


# ---------------------------------------------------------------------------
# Core parser
# ---------------------------------------------------------------------------

def parse_par_file(par_path: Path) -> list[dict]:
    """
    Parse a single CATSS .par file into a list of alignment entries.

    Each entry is a dict with keys:
      book, chapter, verse, word_position, hebrew_word, greek_word,
      alignment_type, notes

    Books mapping to None in CATSS_BOOK_MAP are silently skipped.
    Unknown book names print a warning and are skipped.
    """
    text = par_path.read_text(encoding="utf-8", errors="replace")
    raw_lines = text.split("\n")

    # --- Join continuation lines (ending with #) ---
    lines: list[str] = []
    i = 0
    while i < len(raw_lines):
        line = raw_lines[i]
        # Check if line ends with # (continuation marker)
        if line.rstrip().endswith("#"):
            # Strip the # and join with next line
            joined = line.rstrip()[:-1]
            i += 1
            while i < len(raw_lines):
                next_line = raw_lines[i]
                joined += next_line
                if not next_line.rstrip().endswith("#"):
                    break
                # Strip # and continue joining
                joined = joined.rstrip()[:-1]
                i += 1
            lines.append(joined)
        else:
            lines.append(line)
        i += 1

    entries: list[dict] = []
    current_book: Optional[str] = None
    current_chapter: int = 0
    current_verse: int = 0
    word_position: int = 0
    skip_book: bool = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # Try to match verse header
        header_match = _VERSE_HEADER_RE.match(stripped)
        if not header_match:
            header_match = _VERSE_HEADER_SIMPLE_RE.match(stripped)
            if header_match:
                # Single-number format like "Ps151 1" -- treat as chapter=1, verse=N
                book_name = header_match.group(1)
                current_chapter = 1
                current_verse = int(header_match.group(2))
                word_position = 0

                if book_name not in CATSS_BOOK_MAP:
                    print(f"WARNING: Unknown CATSS book name '{book_name}' -- skipping")
                    skip_book = True
                    continue

                canonical = CATSS_BOOK_MAP[book_name]
                if canonical is None:
                    skip_book = True
                    continue

                current_book = canonical
                skip_book = False
                continue

        if header_match and header_match.lastindex == 3:
            # Standard "Book chapter:verse" format
            book_name = header_match.group(1)
            current_chapter = int(header_match.group(2))
            current_verse = int(header_match.group(3))
            word_position = 0

            if book_name not in CATSS_BOOK_MAP:
                print(f"WARNING: Unknown CATSS book name '{book_name}' -- skipping")
                skip_book = True
                continue

            canonical = CATSS_BOOK_MAP[book_name]
            if canonical is None:
                skip_book = True
                continue

            current_book = canonical
            skip_book = False
            continue

        if skip_book or current_book is None:
            continue

        # Check for alignment row (contains TAB)
        if "\t" not in line:
            continue

        parts = line.split("\t", maxsplit=1)
        if len(parts) != 2:
            continue

        raw_heb, raw_grk = parts[0], parts[1]

        # Classify alignment type from raw markers BEFORE conversion
        alignment_type = _classify_alignment(raw_heb, raw_grk)

        # Pre-process Hebrew: strip column-b, markers, etc.
        heb_betacode, notes = _preprocess_hebrew(raw_heb)
        grk_betacode = _preprocess_greek(raw_grk)

        # Convert Betacode to Unicode
        hebrew_word = hebrew_betacode_to_unicode(heb_betacode) if heb_betacode else ""
        greek_word = greek_betacode_to_unicode(grk_betacode) if grk_betacode else ""

        # Keep special markers as-is if the original was a marker
        if raw_heb.strip().startswith("---") and not heb_betacode:
            hebrew_word = "---"
        if raw_heb.strip().startswith("--+") and not heb_betacode:
            hebrew_word = "--+"
        if raw_grk.strip() == "---":
            greek_word = "---"
        if "^^^" in raw_heb.strip() and not heb_betacode:
            hebrew_word = "^^^"
        if "^^^" in raw_grk.strip() and not grk_betacode:
            greek_word = "^^^"

        word_position += 1

        entries.append({
            "book": current_book,
            "chapter": current_chapter,
            "verse": current_verse,
            "word_position": word_position,
            "hebrew_word": hebrew_word,
            "greek_word": greek_word,
            "alignment_type": alignment_type,
            "notes": notes,
        })

    return entries


# ---------------------------------------------------------------------------
# Multi-file parsing
# ---------------------------------------------------------------------------

def parse_all_par_files(catss_dir: Path) -> tuple[list[dict], list[str]]:
    """
    Parse all .par files in *catss_dir*.

    Returns (entries, skipped_book_names) where *skipped_book_names* is a
    deduplicated list of CATSS book names that were mapped to None.
    """
    all_entries: list[dict] = []
    skipped: set[str] = set()

    par_files = sorted(catss_dir.glob("*.par"))
    if not par_files:
        print(f"WARNING: No .par files found in {catss_dir}")
        return [], []

    for par_path in par_files:
        # Pre-scan for book names that will be skipped
        with par_path.open(encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                m = _VERSE_HEADER_RE.match(raw_line.strip())
                if not m:
                    m = _VERSE_HEADER_SIMPLE_RE.match(raw_line.strip())
                if m:
                    bname = m.group(1)
                    if bname in CATSS_BOOK_MAP and CATSS_BOOK_MAP[bname] is None:
                        skipped.add(bname)
                    break  # only need first header per file

        entries = parse_par_file(par_path)
        all_entries.extend(entries)

    return all_entries, sorted(skipped)


# ---------------------------------------------------------------------------
# Strong's matching
# ---------------------------------------------------------------------------

def _strip_hebrew(word: str) -> str:
    """Strip niqqud, cantillation, and dagesh from a Hebrew word for matching."""
    return _HEBREW_STRIP_RE.sub("", word)


def _strip_greek(word: str) -> str:
    """NFKD decompose Greek word and strip combining marks for matching."""
    decomposed = unicodedata.normalize("NFKD", word)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _has_dagesh_candidate(hebrew_word: str) -> bool:
    """Return True if the Hebrew word contains bet/kaf/pe (dagesh-ambiguous)."""
    return any(ch in _DAGESH_CANDIDATES for ch in hebrew_word)


def _match_strongs(entries: list[dict], conn: sqlite3.Connection) -> dict:
    """
    Attempt to match alignment entries to Strong's numbers from words_mt
    and words_lxx.

    Three matching strategies (tried in order for each entry):
    1. Exact match: stripped CATSS word == stripped morphhb/LXX word
    2. Multi-word split: CATSS entry has spaces → try each sub-word
    3. Prefix-stripped: morphhb uses ``/`` prefix separators (בְּ/רֵאשִׁית)
       → after niqqud stripping, ``ב/ראשית`` won't match ``בראשית``
       → we also store a prefix-stripped variant (``/`` removed)

    Returns a stats dict with match counts.
    """
    # Build Hebrew lookup: (book, chapter, verse) -> {stripped_word: strongs}
    # We store BOTH the raw-stripped form and the /-stripped form so that
    # morphhb "בְּ/רֵאשִׁית" → stripped "ב/ראשית" AND "בראשית" are both
    # findable. CATSS "בראשית" (no /) will match the second form.
    heb_lookup: dict[tuple, dict[str, str]] = {}
    for row in conn.execute(
        "SELECT book, chapter, verse, hebrew_word, strongs_number "
        "FROM words_mt WHERE hebrew_word IS NOT NULL AND strongs_number IS NOT NULL"
    ):
        key = (row["book"], row["chapter"], row["verse"])
        if key not in heb_lookup:
            heb_lookup[key] = {}
        stripped = _strip_hebrew(row["hebrew_word"])
        if stripped:
            heb_lookup[key][stripped] = row["strongs_number"]
            # Also store with / removed — CATSS doesn't have prefix separators
            no_slash = stripped.replace("/", "")
            if no_slash != stripped:
                heb_lookup[key][no_slash] = row["strongs_number"]

    # Build Greek lookup: (book, chapter, verse) -> {stripped_word: strongs}
    grk_lookup: dict[tuple, dict[str, str]] = {}
    for row in conn.execute(
        "SELECT book, chapter, verse, greek_word, lxx_strongs_number "
        "FROM words_lxx WHERE greek_word IS NOT NULL AND lxx_strongs_number IS NOT NULL"
    ):
        key = (row["book"], row["chapter"], row["verse"])
        if key not in grk_lookup:
            grk_lookup[key] = {}
        stripped = _strip_greek(row["greek_word"])
        if stripped:
            grk_lookup[key][stripped] = row["lxx_strongs_number"]

    # Match entries
    stats = {
        "heb_matched": 0,
        "grk_matched": 0,
        "heb_total": 0,
        "grk_total": 0,
        "dagesh_total": 0,
        "dagesh_matched": 0,
    }

    for entry in entries:
        verse_key = (entry["book"], entry["chapter"], entry["verse"])
        heb_word = entry["hebrew_word"]
        grk_word = entry["greek_word"]

        # Hebrew Strong's matching
        if heb_word and heb_word not in ("---", "--+", "^^^"):
            stats["heb_total"] += 1
            is_dagesh = _has_dagesh_candidate(heb_word)
            if is_dagesh:
                stats["dagesh_total"] += 1

            stripped_heb = _strip_hebrew(heb_word)
            verse_heb = heb_lookup.get(verse_key, {})
            matched_heb = False

            # Strategy 1: exact match
            if stripped_heb in verse_heb:
                entry["hebrew_strongs"] = verse_heb[stripped_heb]
                matched_heb = True
            # Strategy 2: multi-word CATSS entry → try each sub-word
            elif " " in stripped_heb:
                for sub_word in stripped_heb.split():
                    sub_stripped = sub_word.strip()
                    if sub_stripped and sub_stripped in verse_heb:
                        # Take the first matching sub-word's Strong's
                        entry["hebrew_strongs"] = verse_heb[sub_stripped]
                        matched_heb = True
                        break

            if matched_heb:
                entry["confidence"] = "verified"
                stats["heb_matched"] += 1
                if is_dagesh:
                    stats["dagesh_matched"] += 1
            else:
                entry.setdefault("hebrew_strongs", "")

        # Greek Strong's matching
        if grk_word and grk_word not in ("---", "--+", "^^^"):
            stats["grk_total"] += 1
            stripped_grk = _strip_greek(grk_word)
            verse_grk = grk_lookup.get(verse_key, {})
            matched_grk = False

            # Strategy 1: exact match
            if stripped_grk in verse_grk:
                entry["greek_strongs"] = verse_grk[stripped_grk]
                matched_grk = True
            # Strategy 2: multi-word CATSS entry → try each sub-word
            elif " " in stripped_grk:
                for sub_word in stripped_grk.split():
                    sub_stripped = sub_word.strip()
                    if sub_stripped and sub_stripped in verse_grk:
                        entry["greek_strongs"] = verse_grk[sub_stripped]
                        matched_grk = True
                        break

            if matched_grk:
                if entry.get("confidence") != "verified":
                    entry["confidence"] = "verified"
                stats["grk_matched"] += 1
            else:
                entry.setdefault("greek_strongs", "")

        # Defaults
        entry.setdefault("hebrew_strongs", "")
        entry.setdefault("greek_strongs", "")
        entry.setdefault("confidence", "parsed")

    return stats


# ---------------------------------------------------------------------------
# Versification cross-check
# ---------------------------------------------------------------------------

def _versification_check(entries: list[dict], conn: sqlite3.Connection) -> dict:
    """
    Cross-check alignment entries against verses_mt and verses_lxx / verse_map.

    Returns stats dict with orphan counts.
    """
    # Collect unique verse references
    verse_refs = {(e["book"], e["chapter"], e["verse"]) for e in entries}

    # Check MT
    mt_found = set()
    for ref in verse_refs:
        row = conn.execute(
            "SELECT 1 FROM verses_mt WHERE book=? AND chapter=? AND verse=?",
            ref,
        ).fetchone()
        if row:
            mt_found.add(ref)

    # Check LXX (direct or via verse_map)
    lxx_found = set()
    for ref in verse_refs:
        row = conn.execute(
            "SELECT 1 FROM verses_lxx WHERE book=? AND chapter=? AND verse=?",
            ref,
        ).fetchone()
        if row:
            lxx_found.add(ref)
        else:
            # Try verse_map
            row = conn.execute(
                "SELECT 1 FROM verse_map WHERE mt_book=? AND mt_chapter=? AND mt_verse=?",
                ref,
            ).fetchone()
            if row:
                lxx_found.add(ref)

    mt_orphans = verse_refs - mt_found
    lxx_orphans = verse_refs - lxx_found

    return {
        "total_verses": len(verse_refs),
        "mt_found": len(mt_found),
        "mt_orphans": len(mt_orphans),
        "lxx_found": len(lxx_found),
        "lxx_orphans": len(lxx_orphans),
    }


# ---------------------------------------------------------------------------
# Dry-run report
# ---------------------------------------------------------------------------

_SAMPLE_VERSES = [
    ("GEN", 1, 1),
    ("GEN", 6, 4),
    ("DEU", 32, 8),
    ("PSA", 22, 16),
    ("ISA", 7, 14),
    ("ISA", 53, 11),
]


def _dagesh_report(entries: list[dict]) -> None:
    """Print dagesh impact report for the dry-run."""
    total = 0
    dagesh_count = 0
    for e in entries:
        heb = e["hebrew_word"]
        if heb and heb not in ("---", "--+", "^^^"):
            total += 1
            if _has_dagesh_candidate(heb):
                dagesh_count += 1

    if total == 0:
        print("  Dagesh impact: no Hebrew words to check")
        return

    pct = dagesh_count / total * 100
    print(f"  Dagesh-bearing consonants (bet/kaf/pe): {dagesh_count}/{total} ({pct:.1f}%)")
    if pct > 5:
        print(f"  WARNING: {pct:.1f}% of Hebrew words have dagesh-ambiguous consonants.")
        print("    Expected false-positive rate in Strong's matching may be elevated.")


def _print_dry_run_report(entries: list[dict], skipped: list[str]) -> None:
    """Print the dry-run validation report."""
    print("=" * 70)
    print("CATSS Dry-Run Report")
    print("=" * 70)

    # 1. Total entries
    print(f"\n  Total alignment entries parsed: {len(entries)}")

    # 2. Entries per book
    book_counts: Counter = Counter()
    for e in entries:
        book_counts[e["book"]] += 1

    print(f"\n  Entries per book ({len(book_counts)} books):")
    for book in sorted(book_counts.keys()):
        count = book_counts[book]
        flag = " <-- LOW" if count < 50 else ""
        print(f"    {book:6s}: {count:>6d}{flag}")

    # Flag books with 0 entries (expected books that got nothing)
    expected_books = {v for v in CATSS_BOOK_MAP.values() if v is not None}
    missing_books = expected_books - set(book_counts.keys())
    if missing_books:
        print(f"\n  Books with 0 entries (expected but not found): {sorted(missing_books)}")

    # 3. Skipped books
    print(f"\n  {len(skipped)} books skipped (not in MT/LXX canon): {skipped}")

    # 4. Sample output for key verses
    print("\n  Sample output for key verses:")
    for book, ch, vs in _SAMPLE_VERSES:
        verse_entries = [
            e for e in entries
            if e["book"] == book and e["chapter"] == ch and e["verse"] == vs
        ]
        print(f"\n    {book} {ch}:{vs} ({len(verse_entries)} alignments):")
        for e in verse_entries[:5]:
            print(
                f"      [{e['word_position']:>2d}] "
                f"{e['hebrew_word']:<15s} -> {e['greek_word']:<20s} "
                f"({e['alignment_type']})"
            )
        if len(verse_entries) > 5:
            print(f"      ... and {len(verse_entries) - 5} more")

    # 5. Dagesh impact report
    print("\n  Dagesh impact report:")
    _dagesh_report(entries)

    print("\n" + "=" * 70)


# ---------------------------------------------------------------------------
# Main ingestion entry point
# ---------------------------------------------------------------------------

def ingest_catss(
    conn: sqlite3.Connection,
    sources_dir: Path,
    dry_run: bool = False,
) -> None:
    """
    Main entry point for CATSS ingestion.

    Parameters
    ----------
    conn : sqlite3.Connection
        Open database connection (with tables already created).
    sources_dir : Path
        The data/sources directory containing catss/data/catss/parallel_hebrew_greek/.
    dry_run : bool
        If True, only print a validation report (no DB writes).
    """
    catss_dir = sources_dir / "catss" / "data" / "catss" / "parallel_hebrew_greek"
    if not catss_dir.exists():
        print(f"ERROR: CATSS directory not found: {catss_dir}")
        return

    print(f"Parsing CATSS .par files from {catss_dir} ...")
    entries, skipped = parse_all_par_files(catss_dir)
    print(f"Parsed {len(entries)} alignment entries.")

    if dry_run:
        _print_dry_run_report(entries, skipped)
        return

    # --- Full ingest ---
    print("Running Strong's matching ...")
    strongs_stats = _match_strongs(entries, conn)

    print("Running versification cross-check ...")
    vers_stats = _versification_check(entries, conn)

    # DB write within a transaction
    print("Writing to database ...")
    conn.execute("DELETE FROM hebrew_greek_alignment")

    conn.executemany(
        """INSERT INTO hebrew_greek_alignment
           (book, chapter, verse, word_position, hebrew_word, hebrew_strongs,
            greek_word, greek_strongs, alignment_type, confidence, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                e["book"], e["chapter"], e["verse"], e["word_position"],
                e["hebrew_word"], e.get("hebrew_strongs", ""),
                e["greek_word"], e.get("greek_strongs", ""),
                e["alignment_type"], e.get("confidence", "parsed"),
                e["notes"],
            )
            for e in entries
        ],
    )
    conn.commit()

    # --- Summary ---
    total = len(entries)
    book_counts: Counter = Counter(e["book"] for e in entries)

    print("\n" + "=" * 70)
    print("CATSS Ingestion Summary")
    print("=" * 70)
    print(f"  Total inserted: {total}")
    print(f"  Books: {len(book_counts)}")
    for book in sorted(book_counts.keys()):
        print(f"    {book:6s}: {book_counts[book]:>6d}")

    # Strong's match rates
    if strongs_stats["heb_total"] > 0:
        heb_rate = strongs_stats["heb_matched"] / strongs_stats["heb_total"] * 100
        print(f"\n  Hebrew Strong's match rate: "
              f"{strongs_stats['heb_matched']}/{strongs_stats['heb_total']} ({heb_rate:.1f}%)")
        if heb_rate < 60:
            print(f"  WARNING: Strong's match rate is {heb_rate:.1f}%. "
                  "Verify niqqud stripping.")
    else:
        heb_rate = 0
        print("  Hebrew Strong's: no matchable words (words_mt may be empty)")

    if strongs_stats["grk_total"] > 0:
        grk_rate = strongs_stats["grk_matched"] / strongs_stats["grk_total"] * 100
        print(f"  Greek Strong's match rate: "
              f"{strongs_stats['grk_matched']}/{strongs_stats['grk_total']} ({grk_rate:.1f}%)")
    else:
        print("  Greek Strong's: no matchable words (words_lxx may be empty)")

    # Dagesh match rate
    if strongs_stats["dagesh_total"] > 0:
        dagesh_rate = strongs_stats["dagesh_matched"] / strongs_stats["dagesh_total"] * 100
        print(f"  Dagesh-word match rate: "
              f"{strongs_stats['dagesh_matched']}/{strongs_stats['dagesh_total']} ({dagesh_rate:.1f}%)")

    # Versification check
    print(f"\n  Versification cross-check:")
    print(f"    Unique verses in alignment: {vers_stats['total_verses']}")
    print(f"    MT matches:  {vers_stats['mt_found']} "
          f"(orphans: {vers_stats['mt_orphans']})")
    print(f"    LXX matches: {vers_stats['lxx_found']} "
          f"(orphans: {vers_stats['lxx_orphans']})")

    if vers_stats["total_verses"] > 0:
        mt_orphan_pct = vers_stats["mt_orphans"] / vers_stats["total_verses"] * 100
        lxx_orphan_pct = vers_stats["lxx_orphans"] / vers_stats["total_verses"] * 100
        if mt_orphan_pct > 5:
            print(f"  WARNING: {mt_orphan_pct:.1f}% MT orphan verses. "
                  "Check versification data.")
        if lxx_orphan_pct > 5:
            print(f"  WARNING: {lxx_orphan_pct:.1f}% LXX orphan verses. "
                  "Check versification data or verse_map.")

    print("=" * 70)
