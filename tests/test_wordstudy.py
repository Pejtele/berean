"""tests/test_wordstudy.py — Tests for berean/core/wordstudy.py."""

import pytest
from berean.core.wordstudy import word_study, reverse_map, concept_study, list_concepts


def _seed_word_data(db):
    """Seed MT and LXX word data for testing."""
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',1,1,'test verse 1')")
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',1,27,'test verse 27')")
    db.execute("INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number,gloss_en) VALUES ('GEN',1,1,3,'אלהים','H430','God')")
    db.execute("INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number,gloss_en) VALUES ('GEN',1,27,2,'אלהים','H430','God')")
    db.execute("INSERT INTO verses_lxx (book,chapter,verse,greek_text) VALUES ('GEN',1,1,'test lxx')")
    db.execute("INSERT INTO words_lxx (book,chapter,verse,word_position,greek_word,lxx_strongs_number,gloss_en) VALUES ('GEN',1,1,4,'θεός','G2316','God')")
    db.execute("INSERT INTO hebrew_greek_alignment (book,chapter,verse,word_position,hebrew_word,hebrew_strongs,greek_word,greek_strongs,alignment_type,confidence) VALUES ('GEN',1,1,3,'אלהים','H430','θεός','G2316','equivalent','verified')")
    db.execute("INSERT INTO hebrew_greek_alignment (book,chapter,verse,word_position,hebrew_word,hebrew_strongs,greek_word,greek_strongs,alignment_type,confidence) VALUES ('GEN',1,27,2,'אלהים','H430','θεός','G2316','equivalent','verified')")
    db.commit()


def test_word_study_mt(db):
    """H430 should return 2 occurrences from words_mt."""
    _seed_word_data(db)
    result = word_study("H430", db)

    assert result["strongs"] == "H430"
    assert result["total_occurrences"] == 2
    assert len(result["occurrences"]) == 2

    # Verify structure of each occurrence
    for occ in result["occurrences"]:
        assert occ["word"] == "אלהים"
        assert occ["gloss"] == "God"
        assert "reference" in occ
        assert occ["reference"]["book"] == "GEN"
        assert occ["reference"]["chapter"] == 1
        assert "verse_text" in occ


def test_word_study_lxx(db):
    """G2316 should return 1 occurrence from words_lxx."""
    _seed_word_data(db)
    result = word_study("G2316", db)

    assert result["strongs"] == "G2316"
    assert result["total_occurrences"] == 1
    assert len(result["occurrences"]) == 1

    occ = result["occurrences"][0]
    assert occ["word"] == "θεός"
    assert occ["gloss"] == "God"
    assert occ["reference"]["book"] == "GEN"
    assert occ["verse_text"] == "test lxx"


def test_word_study_pagination(db):
    """limit=1 should return 1 occurrence but total_occurrences=2."""
    _seed_word_data(db)
    result = word_study("H430", db, limit=1, offset=0)

    assert result["total_occurrences"] == 2
    assert len(result["occurrences"]) == 1


def test_word_study_pagination_offset(db):
    """offset=1 should skip first occurrence and return the second."""
    _seed_word_data(db)
    result = word_study("H430", db, limit=1, offset=1)

    assert result["total_occurrences"] == 2
    assert len(result["occurrences"]) == 1


def test_word_study_not_found(db):
    """H99999 should return empty results with total_occurrences=0."""
    _seed_word_data(db)
    result = word_study("H99999", db)

    assert result["strongs"] == "H99999"
    assert result["gloss"] is None
    assert result["total_occurrences"] == 0
    assert result["occurrences"] == []


def test_word_study_lang_pl(db):
    """lang='pl' should use gloss_pl when available, fall back to gloss_en."""
    _seed_word_data(db)
    # Add a word with a Polish gloss
    db.execute(
        "INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number,gloss_en,gloss_pl) "
        "VALUES ('GEN',2,1,1,'אל','H410','God','Bóg')"
    )
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',2,1,'test')")
    db.commit()

    result = word_study("H410", db, lang="pl")
    assert result["occurrences"][0]["gloss"] == "Bóg"

    # H430 has no gloss_pl — should fall back to gloss_en
    result_en_fallback = word_study("H430", db, lang="pl")
    assert result_en_fallback["occurrences"][0]["gloss"] == "God"


def test_reverse_map(db):
    """H430 with alignment data should return θεός at 100%."""
    _seed_word_data(db)
    result = reverse_map("H430", db)

    assert result["hebrew_strongs"] == "H430"
    assert result["total_occurrences"] == 2
    assert len(result["translations"]) >= 1
    assert "note" not in result

    # θεός should be the primary translation at 100%
    top = result["translations"][0]
    assert top["greek_word"] == "θεός"
    assert top["greek_strongs"] == "G2316"
    assert top["count"] == 2
    assert abs(top["percentage"] - 100.0) < 0.1

    # Examples should include at least one verse reference
    assert len(top["examples"]) >= 1
    example = top["examples"][0]
    assert "reference" in example


def test_reverse_map_empty_table(db):
    """Empty alignment table should return a note about missing CATSS data."""
    # No seed — alignment table is empty
    result = reverse_map("H430", db)

    assert result["hebrew_strongs"] == "H430"
    assert result["total_occurrences"] == 0
    assert result["translations"] == []
    assert "note" in result
    assert "CATSS" in result["note"]


def test_reverse_map_unknown_strongs(db):
    """H430 with alignment data but H99999 queries unknown strongs."""
    _seed_word_data(db)
    result = reverse_map("H99999", db)

    assert result["hebrew_strongs"] == "H99999"
    assert result["total_occurrences"] == 0
    assert result["translations"] == []
    # Should still have note if no alignment data found, OR just empty translations
    # Either is valid — just verify total_occurrences is 0


def test_list_concepts():
    """list_concepts should return at least 5 concepts including divine_beings."""
    concepts = list_concepts()

    assert isinstance(concepts, list)
    assert len(concepts) >= 5

    names = [c["name"] for c in concepts]
    assert "divine_beings" in names

    # Each entry should have name and description
    for c in concepts:
        assert "name" in c
        assert "description" in c


def test_concept_study(db):
    """divine_beings concept should return mt_results including H430."""
    _seed_word_data(db)
    result = concept_study("divine_beings", db)

    assert result["concept"] == "divine_beings"
    assert "description" in result
    assert "mt_results" in result
    assert "lxx_results" in result

    # H430 should appear in mt_results
    mt_strongs = [r["strongs"] for r in result["mt_results"]]
    assert "H430" in mt_strongs

    # G2316 should appear in lxx_results
    lxx_strongs = [r["strongs"] for r in result["lxx_results"]]
    assert "G2316" in lxx_strongs

    # Verify structure of mt_results entries
    for entry in result["mt_results"]:
        assert "strongs" in entry
        assert "gloss" in entry
        assert "occurrences" in entry
        assert "top_verses" in entry


def test_concept_study_not_found(db):
    """Unknown concept name should raise ValueError."""
    with pytest.raises(ValueError, match="not found"):
        concept_study("nonexistent_concept", db)


def test_concept_study_compound_strongs(db):
    """Compound Strong's (H1121+H430) should run without error."""
    _seed_word_data(db)
    # Seed adjacent words in the same verse
    db.execute(
        "INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number,gloss_en) "
        "VALUES ('GEN',6,2,1,'בני','H1121','sons')"
    )
    db.execute(
        "INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number,gloss_en) "
        "VALUES ('GEN',6,2,2,'האלהים','H430','God')"
    )
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',6,2,'sons of God')")
    db.commit()

    result = concept_study("divine_beings", db)
    # Result must contain the compound term entry in mt_results
    compound_entries = [r for r in result["mt_results"] if "+" in r["strongs"]]
    assert len(compound_entries) >= 1
    compound = compound_entries[0]
    assert "strongs" in compound
    assert "top_verses" in compound
