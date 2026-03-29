"""Map Strong's Hebrew numbers to English glosses in the words_mt table."""

import re
from pathlib import Path

# morphHB prefix/particle pseudo-codes (not real Strong's numbers)
PARTICLE_GLOSSES = {
    "Hb": "in, with, by",
    "Hi": "marker of relation",
    "Hk": "as, like",
    "Hl": "to, for",
    "Hm": "from",
}


def load_strongs_lexicon(lexicon_dir: Path) -> dict[str, str]:
    """Load Strong's Hebrew lexicon from the openscriptures/HebrewLexicon repo.

    The repo contains XML files in StrongHebrewG/ directory with entries like:
    <entry id="H430"><meaning>God, gods</meaning></entry>

    Returns dict mapping "H430" -> "God, gods"

    NOTE: The actual repo format may differ — this function will need adjustment
    when we first run against real data. The interface (dict[str, str]) is stable.
    """
    lexicon = {}
    # Look for XML files in common locations within the HebrewLexicon repo
    xml_dirs = [
        lexicon_dir / "HebrewStrong",
        lexicon_dir / "Strong",
        lexicon_dir,
    ]

    for xml_dir in xml_dirs:
        if not xml_dir.exists():
            continue
        for xml_file in sorted(xml_dir.glob("*.xml")):
            try:
                from lxml import etree
                tree = etree.parse(str(xml_file))
                # Try common XML structures for Strong's lexicons
                for entry in tree.iter():
                    if entry.tag == "entry" or entry.tag.endswith("}entry"):
                        entry_id = entry.get("id", "")
                        if not entry_id.startswith("H"):
                            continue
                        # Look for meaning/gloss/definition text
                        for child in entry:
                            tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                            if tag in ("meaning", "gloss", "definition", "kjv_def", "usage"):
                                # Use itertext() to handle mixed content where
                                # glosses are split across <def> child elements
                                # and surrounding text nodes (e.g., H430 elohim)
                                text = ''.join(child.itertext()).strip()
                                if text:
                                    # Collapse whitespace from mixed content
                                    text = ' '.join(text.split())
                                    lexicon[entry_id] = text
                                    break
            except Exception:
                continue

    return lexicon


def build_glosses(conn, lexicon: dict[str, str] = None, sources_dir: Path = None) -> None:
    """Apply English glosses to words_mt based on Strong's numbers.

    Args:
        conn: SQLite connection
        lexicon: Pre-built dict mapping "H430" -> "God, gods".
                 If None, loads from sources_dir/hebrew-lexicon/
        sources_dir: Path to data/sources/ directory
    """
    if lexicon is None and sources_dir is not None:
        lexicon = load_strongs_lexicon(sources_dir / "hebrew-lexicon")

    if not lexicon:
        print("Warning: No lexicon data available. Skipping glosses.")
        return

    # Get all distinct Strong's numbers that need glossing
    cursor = conn.execute(
        "SELECT DISTINCT strongs_number FROM words_mt WHERE gloss_en IS NULL AND strongs_number IS NOT NULL"
    )
    numbers = [row[0] for row in cursor.fetchall()]

    updated = 0
    for strongs in numbers:
        # Check particle pseudo-codes first
        gloss = PARTICLE_GLOSSES.get(strongs)

        # Try exact match in lexicon
        if gloss is None:
            gloss = lexicon.get(strongs)

        # If not found and has letter suffix (H1254a), try base number (H1254)
        if gloss is None:
            base = re.sub(r'[a-z+]+$', '', strongs)
            if base != strongs:
                gloss = lexicon.get(base)

        if gloss is not None:
            conn.execute(
                "UPDATE words_mt SET gloss_en = ? WHERE strongs_number = ?",
                (gloss, strongs)
            )
            updated += 1

    conn.commit()
    print(f"Glosses applied: {updated}/{len(numbers)} Strong's numbers matched")
