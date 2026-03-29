from berean.ingest.glosses import build_glosses


def test_gloss_applied(db):
    """Strong's number gets mapped to an English gloss."""
    db.execute(
        "INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number) "
        "VALUES ('GEN',1,1,1,'test','H430')"
    )
    db.commit()

    lexicon = {"H430": "God, gods"}
    build_glosses(db, lexicon=lexicon)

    row = db.execute("SELECT gloss_en FROM words_mt WHERE strongs_number='H430'").fetchone()
    assert row["gloss_en"] == "God, gods"


def test_gloss_not_found(db):
    """Words with Strong's numbers not in the lexicon get no gloss (NULL stays)."""
    db.execute(
        "INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number) "
        "VALUES ('GEN',1,1,1,'test','H99999')"
    )
    db.commit()

    lexicon = {"H430": "God, gods"}
    build_glosses(db, lexicon=lexicon)

    row = db.execute("SELECT gloss_en FROM words_mt WHERE strongs_number='H99999'").fetchone()
    assert row["gloss_en"] is None


def test_gloss_with_suffix(db):
    """Strong's numbers with letter suffixes (H1254a) should try base number too."""
    db.execute(
        "INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number) "
        "VALUES ('GEN',1,1,1,'test','H1254a')"
    )
    db.commit()

    lexicon = {"H1254": "to create"}
    build_glosses(db, lexicon=lexicon)

    row = db.execute("SELECT gloss_en FROM words_mt WHERE strongs_number='H1254a'").fetchone()
    assert row["gloss_en"] == "to create"


def test_multiple_words_glossed(db):
    """Multiple words get glossed in one pass."""
    db.execute(
        "INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number) "
        "VALUES ('GEN',1,1,1,'test1','H430')"
    )
    db.execute(
        "INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number) "
        "VALUES ('GEN',1,1,2,'test2','H776')"
    )
    db.commit()

    lexicon = {"H430": "God, gods", "H776": "earth, land"}
    build_glosses(db, lexicon=lexicon)

    rows = db.execute("SELECT gloss_en FROM words_mt ORDER BY word_position").fetchall()
    assert rows[0]["gloss_en"] == "God, gods"
    assert rows[1]["gloss_en"] == "earth, land"
