"""
berean/ingest/lxx.py — Parser for the eliranwong/LXX-Rahlfs-1935 CSV data.

The LXX-Rahlfs-1935 repository stores each data layer in a separate numbered
directory. All layers share a single global sequential word numbering, so
layers can be cross-referenced by word number.

Directory structure expected inside lxx_dir:
  01_*/          — accented Greek word text (one word per row: "1,Ἐν")
  03a_*/         — morphology codes (one code per row: "1,P")
  06_*/          — English glosses (one gloss per row: "1,In")
  07_*/          — Strong's numbers (one number per row: "1,G1722")
  08_*/          — versification: maps verse references to first word numbers
                   ("Gen.1.1,1" means Gen 1:1 starts at word 1)

The versification file lets us determine the word range for every verse:
  - verse N spans words [first_word_N .. first_word_(N+1) - 1]
  - the final verse spans [first_word_last .. max_word_number]

Book IDs use Rahlfs identifiers which differ from OSIS / canonical in several
places. Dual-version books (Joshua, Judges, Daniel) have A/B/Theodotion
variants; we import only the B / Theodotion version (matching the canonical
Protestant canon) and skip the A variant.
"""

import csv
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

def _load_word_csv(csv_path: Path) -> Dict[int, str]:
    """
    Load a two-column CSV of the form ``word_number,value`` into a dict.

    The CSV files in LXX-Rahlfs-1935 have no header row. Each line contains
    a global sequential word number and a single text value (word form,
    morphology code, gloss, or Strong's number).

    Returns {word_number: value_string}.
    """
    result: Dict[int, str] = {}
    with csv_path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        for row in reader:
            if not row or not row[0].strip():
                continue
            word_num = int(row[0].strip())
            # Values may themselves contain commas (e.g. multi-word glosses),
            # so join everything after the first column.
            value = ",".join(row[1:]).strip() if len(row) > 1 else ""
            result[word_num] = value
    return result


def _load_versification_csv(csv_path: Path) -> List[Tuple[str, int]]:
    """
    Load the versification CSV into a sorted list of (reference, first_word) tuples.

    Each row maps a verse reference string (e.g. "Gen.1.1") to the global
    word number at which that verse begins. The list is sorted ascending by
    first_word so we can determine each verse's word range using the next
    entry's first_word - 1 as the upper bound.

    Returns [(reference_str, first_word_number), ...] sorted by first_word.
    """
    rows: List[Tuple[str, int]] = []
    with csv_path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        for row in reader:
            if not row or not row[0].strip():
                continue
            ref = row[0].strip()
            first_word = int(row[1].strip())
            rows.append((ref, first_word))
    rows.sort(key=lambda t: t[1])
    return rows


def _find_single_csv(parent_dir: Path) -> Optional[Path]:
    """
    Return the first CSV file found directly inside *parent_dir*, or None.

    Used when we know a directory contains exactly one data CSV (the real
    LXX-Rahlfs-1935 layout) or a small set of fixtures.
    """
    csvs = list(parent_dir.glob("*.csv"))
    if not csvs:
        return None
    return csvs[0]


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
        csv_file = _find_single_csv(directory)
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
