"""
berean/ingest/mt.py — Parser for the openscriptures/morphhb OSIS XML format.

Parses Westminster Leningrad Codex (WLC) Hebrew Bible data into the Berean
SQLite schema, populating verses_mt and words_mt.

Source format: OSIS XML with namespace http://www.bibletechnologies.net/2003/OSIS/namespace
Word elements carry lemma (Strong's number with optional prefix) and morph attributes.

Strong's number normalization rules (lemma attribute):
  - Strip prefixes: take the last segment after splitting on "/"
    e.g. "b/7225" → "7225", "c/d/776" → "776"
  - Collapse spaces in suffixes: "1254 a" → "1254a"
  - Prepend "H": "7225" → "H7225"

Cantillation marks occupy the Unicode range U+0591–U+05AF (Hebrew trope / trop).
verses_mt stores both:
  - hebrew_text                : voweled text, cantillation stripped
  - hebrew_text_cantillation   : original text with full trop marks
"""

import re
import sqlite3
from pathlib import Path

from lxml import etree

# OSIS XML namespace used throughout the morphhb corpus
OSIS_NS = "http://www.bibletechnologies.net/2003/OSIS/namespace"
NS = {"o": OSIS_NS}

# Regex matching all Hebrew cantillation marks (trope / trop)
# Unicode range U+0591–U+05AF
_CANTILLATION_RE = re.compile(r"[\u0591-\u05AF]")

# Mapping from OSIS book identifiers to Berean canonical book IDs
OSIS_TO_CANONICAL = {
    "Gen": "GEN", "Exod": "EXO", "Lev": "LEV", "Num": "NUM", "Deut": "DEU",
    "Josh": "JOS", "Judg": "JDG", "Ruth": "RUT", "1Sam": "1SA", "2Sam": "2SA",
    "1Kgs": "1KI", "2Kgs": "2KI", "1Chr": "1CH", "2Chr": "2CH", "Ezra": "EZR",
    "Neh": "NEH", "Esth": "EST", "Job": "JOB", "Ps": "PSA", "Prov": "PRO",
    "Eccl": "ECC", "Song": "SNG", "Isa": "ISA", "Jer": "JER", "Lam": "LAM",
    "Ezek": "EZK", "Dan": "DAN", "Hos": "HOS", "Joel": "JOL", "Amos": "AMO",
    "Obad": "OBA", "Jonah": "JON", "Mic": "MIC", "Nah": "NAM", "Hab": "HAB",
    "Zeph": "ZEP", "Hag": "HAG", "Zech": "ZEC", "Mal": "MAL",
}


def normalize_strongs(lemma: str) -> str:
    """
    Normalize a Strong's number from the morphhb lemma attribute.

    The lemma attribute can contain grammatical prefixes separated by "/":
      "b/7225"   — prefixed bet
      "c/853"    — prefixed vav + 853
      "c/d/776"  — two prefixes + 776
      "1254 a"   — bare number with letter suffix separated by a space
      "430"      — plain number

    Returns a canonical "H<number>" string, e.g. "H7225", "H1254a", "H430".
    """
    # Take the last segment after splitting on "/"
    core = lemma.split("/")[-1]
    # Collapse any spaces (e.g. "1254 a" → "1254a")
    core = core.replace(" ", "")
    return f"H{core}"


def strip_cantillation(text: str) -> str:
    """
    Remove all Hebrew cantillation marks (trope) from *text*.

    Cantillation marks are Unicode code points U+0591–U+05AF. Removing them
    leaves the vowel points (niqqud) intact, giving the fully-voweled text
    without melodic accents.
    """
    return _CANTILLATION_RE.sub("", text)


def parse_mt_file(conn: sqlite3.Connection, xml_path: Path) -> None:
    """
    Parse a single morphhb OSIS XML file and insert its data into the database.

    Inserts rows into verses_mt and words_mt within a single transaction.
    The caller is responsible for committing (ingest_mt commits after all files;
    unit tests use an in-memory db and rely on autocommit via the fixture).

    Parameters
    ----------
    conn:
        Open SQLite connection with Berean schema already created.
    xml_path:
        Path to an OSIS XML file (e.g. Gen.xml from morphhb/wlc/).
    """
    tree = etree.parse(str(xml_path))
    root = tree.getroot()

    verse_rows = []
    word_rows = []

    # xpath returns all <verse> elements regardless of nesting depth
    verses = root.xpath("//o:verse", namespaces=NS)

    for verse_el in verses:
        osis_id = verse_el.get("osisID")
        if not osis_id:
            continue

        # osisID format: "Gen.1.1"
        parts = osis_id.split(".")
        if len(parts) != 3:
            continue

        osis_book, chapter_str, verse_str = parts
        book = OSIS_TO_CANONICAL.get(osis_book)
        if book is None:
            # Unknown book — skip silently (allows partial corpus parsing)
            continue

        chapter = int(chapter_str)
        verse_num = int(verse_str)

        # Collect word elements
        word_els = verse_el.xpath("o:w", namespaces=NS)

        # Build verse texts from word text content
        word_texts_cantillation = []
        for w_el in word_els:
            text = (w_el.text or "").strip()
            if text:
                word_texts_cantillation.append(text)

        hebrew_text_cantillation = " ".join(word_texts_cantillation)
        hebrew_text = strip_cantillation(hebrew_text_cantillation)

        # Transliteration: placeholder — proper transliteration to be added later
        transliteration = hebrew_text

        verse_rows.append((
            book,
            chapter,
            verse_num,
            hebrew_text,
            hebrew_text_cantillation,
            transliteration,
        ))

        # Build word rows
        position = 1
        for w_el in word_els:
            word_text_cantillation = (w_el.text or "").strip()
            if not word_text_cantillation:
                continue

            word_text = strip_cantillation(word_text_cantillation)
            lemma = w_el.get("lemma", "")
            morph = w_el.get("morph", "")

            strongs = normalize_strongs(lemma) if lemma else None

            word_rows.append((
                book,
                chapter,
                verse_num,
                position,
                word_text,
                word_text,   # transliteration placeholder
                strongs,
                morph,
                None,        # gloss_en — not available in morphhb source
                None,        # gloss_pl — not available in morphhb source
            ))
            position += 1

    conn.executemany(
        """
        INSERT OR REPLACE INTO verses_mt
            (book, chapter, verse, hebrew_text, hebrew_text_cantillation, transliteration)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        verse_rows,
    )

    conn.executemany(
        """
        INSERT INTO words_mt
            (book, chapter, verse, word_position, hebrew_word, transliteration,
             strongs_number, morphology, gloss_en, gloss_pl)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        word_rows,
    )


def ingest_mt(conn: sqlite3.Connection, sources_dir: Path) -> None:
    """
    Ingest the full morphhb corpus into the database.

    Deletes all existing MT data, then parses every .xml file found under
    ``sources_dir/morphhb/wlc/`` and commits the result.

    Parameters
    ----------
    conn:
        Open SQLite connection with Berean schema already created.
    sources_dir:
        Root directory containing downloaded source corpora. The morphhb
        files are expected at ``sources_dir/morphhb/wlc/*.xml``.
    """
    conn.execute("DELETE FROM words_mt")
    conn.execute("DELETE FROM verses_mt")

    wlc_dir = sources_dir / "morphhb" / "wlc"
    xml_files = sorted(wlc_dir.glob("*.xml"))

    for xml_path in xml_files:
        parse_mt_file(conn, xml_path)

    conn.commit()
