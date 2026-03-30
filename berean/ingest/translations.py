"""
berean/ingest/translations.py — Parsers for Bible translation sources.

Handles three translation formats:

1. OSIS XML with milestone verse markers (KJV, Biblia Gdańska):
   Verses are delimited by self-closing <verse sID="..."/> and <verse eID="..."/>
   milestone elements rather than container elements. Text and inline markup
   (e.g. <transChange>) appear as siblings between the milestones.

2. USFX XML (Brenton LXX in English):
   Structure: <book id="GEN"> → <c id="1"/> → <v id="1"/>text...<v id="2"/>text...
   Verse text runs from a <v> element until the next <v>, <c>, or end of parent.

All parsers insert into the verses_translations table, which has a UNIQUE
constraint on (book, chapter, verse, translation_id), so re-running is safe
with INSERT OR REPLACE.
"""

import sqlite3
from pathlib import Path

from lxml import etree

# OSIS XML namespace
OSIS_NS = "http://www.bibletechnologies.net/2003/OSIS/namespace"

# Mapping from OSIS book identifiers to Berean canonical book IDs.
# Reused from the MT parser; covers the full Protestant OT canon.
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

# USFX book IDs largely match canonical already, but a few differ.
# USFX uses 3-letter uppercase codes; map any that don't match canonical.
USFX_TO_CANONICAL = {
    "GEN": "GEN", "EXO": "EXO", "LEV": "LEV", "NUM": "NUM", "DEU": "DEU",
    "JOS": "JOS", "JDG": "JDG", "RUT": "RUT", "1SA": "1SA", "2SA": "2SA",
    "1KI": "1KI", "2KI": "2KI", "1CH": "1CH", "2CH": "2CH", "EZR": "EZR",
    "NEH": "NEH", "EST": "EST", "JOB": "JOB", "PSA": "PSA", "PRO": "PRO",
    "ECC": "ECC", "SNG": "SNG", "ISA": "ISA", "JER": "JER", "LAM": "LAM",
    "EZK": "EZK", "DAN": "DAN", "HOS": "HOS", "JOL": "JOL", "AMO": "AMO",
    "OBA": "OBA", "JON": "JON", "MIC": "MIC", "NAM": "NAM", "HAB": "HAB",
    "ZEP": "ZEP", "HAG": "HAG", "ZEC": "ZEC", "MAL": "MAL",
    # Alternative 3-letter codes sometimes used in USFX files
    "EZE": "EZK", "EZR": "EZR", "NAH": "NAM", "SNG": "SNG",
    # Deuterocanonical books present in Brenton
    "TOB": "TOB", "JDT": "JDT", "WIS": "WIS", "SIR": "SIR", "BAR": "BAR",
    "1MA": "1MA", "2MA": "2MA",
}

# Qualified tag names for OSIS elements (avoids repeated string formatting)
_OSIS_VERSE_TAG = "{%s}verse" % OSIS_NS
_OSIS_TRANSCHANGE_TAG = "{%s}transChange" % OSIS_NS


def parse_osis_milestone(
    conn: sqlite3.Connection,
    xml_path: Path,
    translation_id: str,
    language: str,
) -> None:
    """
    Parse an OSIS XML file that uses milestone verse markers and insert all
    verses into verses_translations.

    Milestone format: verses are not XML containers. Instead, a self-closing
    ``<verse sID="Gen.1.1"/>`` marks the start and ``<verse eID="Gen.1.1"/>``
    marks the end. The verse text (and any inline markup) appears between these
    two milestones as siblings in the document tree.

    Strategy: iterate the entire element tree with ``iter()``. Track whether we
    are "inside" a verse by watching for sID and eID attributes. While inside,
    accumulate the ``text`` and ``tail`` of every element encountered, plus the
    ``text`` of ``<transChange>`` elements (KJV italicised supplied words).

    Parameters
    ----------
    conn:
        Open SQLite connection with the Berean schema.
    xml_path:
        Path to the OSIS XML source file.
    translation_id:
        Identifier stored in the translation_id column (e.g. "KJV", "BG").
    language:
        ISO 639-1 language code stored in the language column (e.g. "en", "pl").
    """
    tree = etree.parse(str(xml_path))
    root = tree.getroot()

    rows = []

    # State for the current verse being collected
    current_ref: str | None = None      # e.g. "Gen.1.1"
    collecting: bool = False
    text_parts: list[str] = []

    for elem in root.iter():
        tag = elem.tag

        if tag == _OSIS_VERSE_TAG:
            sid = elem.get("sID")
            eid = elem.get("eID")

            if sid is not None:
                # Start of a new verse milestone — begin collecting
                current_ref = sid
                collecting = True
                text_parts = []

                # The milestone element itself may have a tail (text after the
                # self-closing tag and before the next sibling).
                if elem.tail:
                    text_parts.append(elem.tail)

            elif eid is not None and collecting and eid == current_ref:
                # End of the current verse milestone — finalize and store
                collecting = False

                verse_text = "".join(text_parts).strip()
                if verse_text and current_ref:
                    row = _parse_osis_ref(current_ref, verse_text, translation_id, language)
                    if row is not None:
                        rows.append(row)

                current_ref = None
                text_parts = []

        elif collecting:
            # We are inside a verse. Collect text content from inline elements.
            # <transChange> carries supplied/italicised words — include their text.
            # For all other inline elements (notes, etc.) we still want their
            # tail text (text after the closing tag, before the next sibling).
            if elem.text:
                text_parts.append(elem.text)
            if elem.tail:
                text_parts.append(elem.tail)

    conn.executemany(
        """
        INSERT OR REPLACE INTO verses_translations
            (book, chapter, verse, translation_id, language, verse_text)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def parse_osis_container(
    conn: sqlite3.Connection,
    xml_path: Path,
    translation_id: str,
    language: str,
) -> None:
    """Parse OSIS XML with container verse elements: <verse osisID="Gen.1.1">text</verse>."""
    tree = etree.parse(str(xml_path))
    root = tree.getroot()
    rows = []

    for verse_el in root.iter("{%s}verse" % OSIS_NS):
        osis_id = verse_el.get("osisID")
        if not osis_id:
            continue
        # Get all text content inside the verse element
        verse_text = "".join(verse_el.itertext()).strip()
        if verse_text:
            row = _parse_osis_ref(osis_id, verse_text, translation_id, language)
            if row is not None:
                rows.append(row)

    conn.executemany(
        """INSERT OR REPLACE INTO verses_translations
            (book, chapter, verse, translation_id, language, verse_text)
        VALUES (?, ?, ?, ?, ?, ?)""",
        rows,
    )


def _parse_osis_ref(
    ref: str,
    verse_text: str,
    translation_id: str,
    language: str,
) -> tuple | None:
    """
    Parse an OSIS reference string ("Gen.1.1") into a DB row tuple.

    Returns None if the book is not in OSIS_TO_CANONICAL (allows partial
    corpus files without raising errors).
    """
    parts = ref.split(".")
    if len(parts) < 3:
        return None

    # OSIS refs may have extra suffixes (e.g. "Gen.1.1.seID.00002") — use first 3 parts only
    osis_book, chapter_str, verse_str = parts[0], parts[1], parts[2]
    book = OSIS_TO_CANONICAL.get(osis_book)
    if book is None:
        return None

    return (book, int(chapter_str), int(verse_str), translation_id, language, verse_text)


def parse_brenton_usfx(conn: sqlite3.Connection, xml_path: Path) -> None:
    """
    Parse a USFX XML file containing Brenton's English translation of the LXX
    and insert all verses into verses_translations.

    USFX structure::

        <usfx>
          <book id="GEN">
            <c id="1"/>
            <p>
              <v id="1"/>In the beginning God made the heaven and the earth.
              <v id="2"/>But the earth was unsightly and unfurnished.
            </p>
          </book>
        </usfx>

    Verse text runs from a ``<v>`` element's tail until the next ``<v>``, the
    next ``<c>``, or the end of the containing block element. We collect text
    by iterating over each ``<book>`` block-by-block.

    Parameters
    ----------
    conn:
        Open SQLite connection with the Berean schema.
    xml_path:
        Path to the USFX XML source file.
    """
    tree = etree.parse(str(xml_path))
    root = tree.getroot()

    rows = []

    for book_el in root.iter("book"):
        usfx_id = book_el.get("id", "").upper()
        book = USFX_TO_CANONICAL.get(usfx_id)
        if book is None:
            # Unknown book — skip silently
            continue

        current_chapter: int = 0

        # Walk every element within the book in document order.
        # We use iter() which visits all descendants recursively.
        # State machine: track current verse number and accumulate text.
        current_verse: int | None = None
        verse_parts: list[str] = []

        def _flush(b, ch, vs, parts, result):
            """Finalize the current verse and append to result list."""
            text = "".join(parts).strip()
            if text and vs is not None:
                result.append((b, ch, vs, "Brenton", "en", text))

        for elem in book_el.iter():
            tag = elem.tag

            if tag == "c":
                # Chapter marker — flush current verse and advance chapter
                _flush(book, current_chapter, current_verse, verse_parts, rows)
                current_verse = None
                verse_parts = []
                try:
                    current_chapter = int(elem.get("id", "0"))
                except ValueError:
                    pass

            elif tag == "v":
                # Verse marker — flush previous verse and start new one
                _flush(book, current_chapter, current_verse, verse_parts, rows)
                try:
                    current_verse = int(elem.get("id", "0"))
                except ValueError:
                    current_verse = None
                verse_parts = []
                # The tail of <v> is the verse text up to the next sibling
                if elem.tail:
                    verse_parts.append(elem.tail)

            elif current_verse is not None:
                # Other inline content inside a verse — collect its text and tail
                if elem.text:
                    verse_parts.append(elem.text)
                if elem.tail:
                    verse_parts.append(elem.tail)

        # Flush the last verse in the book
        _flush(book, current_chapter, current_verse, verse_parts, rows)

    conn.executemany(
        """
        INSERT OR REPLACE INTO verses_translations
            (book, chapter, verse, translation_id, language, verse_text)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def ingest_translations(conn: sqlite3.Connection, sources_dir: Path) -> None:
    """
    Ingest all translation sources into verses_translations.

    Clears the table, then parses:
    - KJV (OSIS milestone format, English)
    - Biblia Gdańska (OSIS milestone format, Polish)
    - Brenton LXX (USFX format, English)

    Parameters
    ----------
    conn:
        Open SQLite connection with the Berean schema.
    sources_dir:
        Root directory containing downloaded source corpora.
    """
    conn.execute("DELETE FROM verses_translations")

    # Try multiple known locations for each source
    kjv_paths = [
        sources_dir / "open-bibles" / "eng-kjv.osis.xml",
        sources_dir / "kjv" / "kjv.xml",
    ]
    gdanska_paths = [
        sources_dir / "open-bibles" / "pol-gdanska.osis.xml",
        sources_dir / "gdanska" / "bg.xml",
    ]
    brenton_paths = [
        sources_dir / "brenton" / "eng-Brenton_usfx.xml",
        sources_dir / "brenton" / "brenton.xml",
    ]

    for p in kjv_paths:
        if p.exists():
            parse_osis_milestone(conn, p, "KJV", "en")
            break

    for p in gdanska_paths:
        if p.exists():
            # BG uses container <verse> elements, not milestones
            parse_osis_container(conn, p, "BG", "pl")
            break

    for p in brenton_paths:
        if p.exists():
            parse_brenton_usfx(conn, p)
            break

    conn.commit()
