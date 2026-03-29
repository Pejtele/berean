"""
berean/ingest/lxx.py — Parser for the eliranwong/LXX-Rahlfs-1935 CSV data.

The LXX-Rahlfs-1935 repository stores each data layer in a separate numbered
directory. All layers share a single global sequential word numbering, so
layers can be cross-referenced by word number.

Directory structure expected inside lxx_dir (real repo has multiple files per
directory — we pick specific ones):

  01_wordlist_unicode/
    text_accented.csv   — accented Greek text: "1\\t1\\tἐν"  (3 tab-separated cols)

  03a_morphology_with_JTauber_patches/
    patched_623693.csv  — morphology codes: "1\\tP"  (2 tab-separated cols)

  06_English_gloss/
    beta.csv            — English glosses: "1\\tin"  (2 tab-separated cols)

  07_StrongNumber/
    final_Strongs.csv   — Strong's numbers: "1\\tG1722"  (2 tab-separated cols)

  08_versification/
    ccat/E-verse.csv    — verse boundaries: "1\\t1\\t「Gen 1:1」"  (3 tab-separated cols)

The versification file lets us determine the word range for every verse:
  - verse N spans words [first_word_N .. first_word_(N+1) - 1]
  - the final verse spans [first_word_last .. max_word_number]

Book IDs use Rahlfs identifiers which differ from OSIS / canonical in several
places. Dual-version books (Joshua, Judges, Daniel) have A/B/Theodotion
variants; we import only the B / Theodotion version (matching the canonical
Protestant canon) and skip the A variant.
"""

import csv
import re
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Book ID mapping: Rahlfs IDs → Berean canonical IDs
# ---------------------------------------------------------------------------
# Books absent from this mapping (e.g. JoshA, JudgA, Dan non-Theodotion)
# will be silently skipped so that only one version per canonical book enters
# the database.
RAHLFS_TO_CANONICAL = {
    "Gen": "GEN", "Exod": "EXO", "Lev": "LEV", "Num": "NUM", "Deut": "DEU",
    # B / preferred versions of dual-tradition books
    "JoshB": "JOS", "JudgB": "JDG", "Ruth": "RUT",
    "1Sam": "1SA", "2Sam": "2SA", "1Kgs": "1KI", "2Kgs": "2KI",
    "1Chr": "1CH", "2Chr": "2CH",
    "1Esd": "1ES", "Ezra": "EZR", "Neh": "NEH",
    "Esth": "EST", "Job": "JOB", "Ps": "PSA", "Prov": "PRO",
    "Eccl": "ECC", "Song": "SNG",
    "Isa": "ISA", "Jer": "JER", "Lam": "LAM", "Ezek": "EZK",
    # Theodotion Daniel — preferred over OG version
    "DanTh": "DAN",
    "Hos": "HOS", "Joel": "JOL", "Amos": "AMO",
    "Obad": "OBA", "Jonah": "JON", "Mic": "MIC", "Nah": "NAM",
    "Hab": "HAB", "Zeph": "ZEP", "Hag": "HAG", "Zech": "ZEC", "Mal": "MAL",
    # Deuterocanonical / Apocrypha
    "Tob": "TOB", "TobBA": "TOB", "TobS": "TOB",
    "Jdt": "JDT", "Wis": "WIS", "Sir": "SIR", "Bar": "BAR",
    "1Macc": "1MA", "2Macc": "2MA", "3Macc": "3MA", "4Macc": "4MA",
    # JoshA, JudgA, Dan (OG) intentionally omitted — use B/Theodotion only
}


# ---------------------------------------------------------------------------
# CSV loading helpers
# ---------------------------------------------------------------------------

def _detect_delimiter(csv_path: Path) -> str:
    """
    Auto-detect the delimiter of a CSV file by inspecting the first line.

    The real LXX-Rahlfs-1935 repo uses tab-separated files while the test
    fixtures may use commas.  We check whether the first non-empty line
    contains a tab character; if so, use tab, otherwise comma.
    """
    with csv_path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                return "\t" if "\t" in line else ","
    return ","


def _load_word_csv(csv_path: Path) -> Dict[int, str]:
    """
    Load a word-level CSV into a dict mapping word_number -> value.

    Handles two formats found in LXX-Rahlfs-1935:
      - 2-column: ``word_number <sep> value``
      - 3-column: ``word_number <sep> word_number <sep> value``
        (used by text_accented.csv where the second column duplicates the id)

    The value is always the *last* column.  The word number is always the
    *first* column.

    Returns {word_number: value_string}.
    """
    delimiter = _detect_delimiter(csv_path)
    result: Dict[int, str] = {}
    with csv_path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh, delimiter=delimiter)
        for row in reader:
            if not row or not row[0].strip():
                continue
            word_num = int(row[0].strip())
            # Take the last column as the value — works for both 2-col and
            # 3-col layouts.
            value = row[-1].strip() if len(row) > 1 else ""
            result[word_num] = value
    return result


# Pattern for E-verse.csv references: 「Book ch:vs」
_EVERSE_REF_RE = re.compile(r"「(.+?)\s+(\d+):(\d+)」")


def _load_versification_csv(csv_path: Path) -> List[Tuple[str, int]]:
    """
    Load the versification CSV into a sorted list of (reference, first_word)
    tuples.

    Handles two formats:
      - Dot-delimited (fixtures): ``Book.ch.vs <sep> first_word``
      - E-verse bracket format (real repo):
        ``word_num <sep> word_num <sep> 「Book ch:vs」``
        Here the first column is the word number that starts the verse.

    Returns [(reference_str, first_word_number), ...] sorted by first_word.
    The reference_str is always normalised to ``Book.chapter.verse`` for
    downstream parsing by ``_parse_ref()``.
    """
    delimiter = _detect_delimiter(csv_path)
    rows: List[Tuple[str, int]] = []
    with csv_path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh, delimiter=delimiter)
        for row in reader:
            if not row or not row[0].strip():
                continue

            # Detect format by checking for bracket characters in last col.
            last_col = row[-1].strip() if row else ""
            if "「" in last_col:
                # E-verse format: word_num \t word_num \t 「Book ch:vs」
                m = _EVERSE_REF_RE.search(last_col)
                if m is None:
                    continue
                book, chapter, verse = m.group(1), m.group(2), m.group(3)
                ref = f"{book}.{chapter}.{verse}"
                first_word = int(row[0].strip())
            else:
                # Dot-delimited format: Book.ch.vs <sep> first_word
                ref = row[0].strip()
                first_word = int(row[1].strip())

            rows.append((ref, first_word))

    rows.sort(key=lambda t: t[1])
    return rows


# ---------------------------------------------------------------------------
# File-finding helpers
# ---------------------------------------------------------------------------

# Known target file names per directory prefix.  When a directory contains
# multiple CSVs we pick the one listed here.  The versification entry uses
# a subpath (ccat/E-verse.csv) because the target lives in a subdirectory.
_TARGET_FILES: Dict[str, List[str]] = {
    "01_":  ["text_accented.csv"],
    "03a_": ["patched_623693.csv", "patched_623685.csv"],
    "06_":  ["beta.csv"],
    "07_":  ["final_Strongs.csv"],
    "08_":  ["ccat/E-verse.csv"],
}


def _find_target_csv(parent_dir: Path, prefix: str) -> Optional[Path]:
    """
    Find the correct CSV file inside *parent_dir* for the given *prefix*.

    First tries known target names from _TARGET_FILES.  Falls back to the
    first ``*.csv`` in the directory (for simple fixture layouts that have
    exactly one CSV).
    """
    candidates = _TARGET_FILES.get(prefix, [])
    for name in candidates:
        path = parent_dir / name
        if path.exists():
            return path

    # Fallback: pick the first CSV directly inside the directory.
    csvs = sorted(parent_dir.glob("*.csv"))
    return csvs[0] if csvs else None


def _find_dir_by_prefix(lxx_dir: Path, prefix: str) -> Optional[Path]:
    """
    Find the first subdirectory of *lxx_dir* whose name starts with *prefix*.

    The LXX-Rahlfs-1935 repository names directories with a numeric prefix
    followed by a descriptive label (e.g. "01_wordlist_unicode"). Using a
    prefix match makes the code robust to future directory renames while still
    working with the simplified fixture names used in tests.
    """
    for entry in sorted(lxx_dir.iterdir()):
        if entry.is_dir() and entry.name.startswith(prefix):
            return entry
    return None


# ---------------------------------------------------------------------------
# Reference parsing
# ---------------------------------------------------------------------------

def _parse_ref(ref: str) -> Optional[Tuple[str, int, int]]:
    """
    Parse a Rahlfs verse reference string into (canonical_book, chapter, verse).

    Reference format: "Book.chapter.verse" e.g. "Gen.1.1", "DanTh.3.24".

    Returns None for references whose book is not in RAHLFS_TO_CANONICAL so
    that the caller can skip them cleanly.
    """
    parts = ref.split(".")
    if len(parts) != 3:
        return None
    rahlfs_book, chapter_str, verse_str = parts
    canonical = RAHLFS_TO_CANONICAL.get(rahlfs_book)
    if canonical is None:
        return None
    return canonical, int(chapter_str), int(verse_str)


# ---------------------------------------------------------------------------
# Main ingestion function
# ---------------------------------------------------------------------------

def ingest_lxx_from_csvs(conn: sqlite3.Connection, lxx_dir: Path) -> None:
    """
    Parse LXX-Rahlfs-1935 CSV data and populate verses_lxx and words_lxx.

    This function is idempotent: it deletes all existing LXX data and
    reloads from the CSV files on every call.

    Parameters
    ----------
    conn:
        Open SQLite connection with Berean schema already created.
    lxx_dir:
        Root directory of the LXX-Rahlfs-1935 data (the directory that
        contains the numbered subdirectories such as "01_wordlist_unicode").
    """
    # ── 1. Locate all required CSV files ─────────────────────────────────────
    prefixes = {
        "01_": "words",
        "03a_": "morphology",
        "06_": "glosses",
        "07_": "strongs",
        "08_": "versification",
    }

    csv_paths: Dict[str, Path] = {}
    for prefix, key in prefixes.items():
        directory = _find_dir_by_prefix(lxx_dir, prefix)
        if directory is None:
            raise FileNotFoundError(
                f"Could not find a directory starting with '{prefix}' in {lxx_dir}"
            )
        csv_file = _find_target_csv(directory, prefix)
        if csv_file is None:
            raise FileNotFoundError(
                f"No CSV file found inside {directory}"
            )
        csv_paths[key] = csv_file

    # ── 2. Load all word-level data into memory ───────────────────────────────
    # Each dict maps global word number → value string.
    words = _load_word_csv(csv_paths["words"])
    morphology = _load_word_csv(csv_paths["morphology"])
    glosses = _load_word_csv(csv_paths["glosses"])
    strongs = _load_word_csv(csv_paths["strongs"])

    # Maximum word number present in the word list; used for the last verse.
    max_word_num = max(words.keys()) if words else 0

    # ── 3. Load versification ─────────────────────────────────────────────────
    # List of (reference_str, first_word_number) sorted ascending by word num.
    versification = _load_versification_csv(csv_paths["versification"])

    # ── 4. Rebuild LXX tables inside a transaction ───────────────────────────
    conn.execute("DELETE FROM words_lxx")
    conn.execute("DELETE FROM verses_lxx")

    verse_rows: list = []
    word_rows: list = []

    for i, (ref, first_word) in enumerate(versification):
        # Determine the last word for this verse: one before the next verse
        # starts, or the overall maximum for the final entry in the list.
        if i + 1 < len(versification):
            last_word = versification[i + 1][1] - 1
        else:
            last_word = max_word_num

        # Parse the reference and skip books not in our mapping
        parsed = _parse_ref(ref)
        if parsed is None:
            continue
        book, chapter, verse_num = parsed

        # ── Build word list for this verse ────────────────────────────────────
        # Collect all word numbers in [first_word .. last_word] that actually
        # exist in the word table (gaps can occur in partial fixtures).
        verse_word_nums = [n for n in range(first_word, last_word + 1) if n in words]

        # Assemble the verse text by joining word forms with spaces.
        greek_text = " ".join(words[n] for n in verse_word_nums)

        # Transliteration: placeholder — proper transliteration to be added later.
        transliteration = greek_text

        verse_rows.append((book, chapter, verse_num, greek_text, transliteration))

        # One word row per token in this verse; word_position is 1-based within
        # the verse (independent of the global word number).
        for position, word_num in enumerate(verse_word_nums, start=1):
            word_rows.append((
                book,
                chapter,
                verse_num,
                position,
                words.get(word_num, ""),
                words.get(word_num, ""),       # transliteration placeholder
                strongs.get(word_num),
                morphology.get(word_num),
                glosses.get(word_num),
                None,                           # gloss_pl — not in source data
            ))

    # ── 5. Bulk insert ────────────────────────────────────────────────────────
    conn.executemany(
        """
        INSERT OR REPLACE INTO verses_lxx
            (book, chapter, verse, greek_text, transliteration)
        VALUES (?, ?, ?, ?, ?)
        """,
        verse_rows,
    )

    conn.executemany(
        """
        INSERT INTO words_lxx
            (book, chapter, verse, word_position, greek_word, transliteration,
             lxx_strongs_number, morphology, gloss_en, gloss_pl)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        word_rows,
    )

    conn.commit()


# ---------------------------------------------------------------------------
# Top-level entry point (used by download/ingest pipeline)
# ---------------------------------------------------------------------------

def ingest_lxx(conn: sqlite3.Connection, sources_dir: Path) -> None:
    """
    Ingest the full LXX-Rahlfs-1935 corpus into the database.

    Delegates to ingest_lxx_from_csvs using the standard subdirectory name
    "lxx-rahlfs" inside *sources_dir*.

    Parameters
    ----------
    conn:
        Open SQLite connection with Berean schema already created.
    sources_dir:
        Root directory containing downloaded source corpora. The LXX CSV
        files are expected under ``sources_dir/lxx-rahlfs/``.
    """
    ingest_lxx_from_csvs(conn, sources_dir / "lxx-rahlfs")
