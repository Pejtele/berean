from berean.core.parallel import parallel_lookup


def _seed_full_data(db):
    """Seed enough data for a full parallel lookup of DEU 32:8."""
    # Book names
    db.execute("""INSERT INTO book_names (book_id, name_en, name_pl, abbrev_en, abbrev_pl, total_chapters)
        VALUES ('DEU', 'Deuteronomy', 'Księga Powtórzonego Prawa', 'Deut', 'Pwt', 34)""")
    # MT verse + words
    db.execute("""INSERT INTO verses_mt (book,chapter,verse,hebrew_text,hebrew_text_cantillation,transliteration)
        VALUES ('DEU',32,8,'בְּהַנְחֵל עֶלְיוֹן גּוֹיִם','בְּהַנְחֵ֤ל עֶלְיוֹן֙ גּוֹיִ֔ם','be-hanchel elyon goyim')""")
    db.execute("""INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number,morphology,gloss_en)
        VALUES ('DEU',32,8,1,'בְּהַנְחֵל','H5157','HVhc3ms','to inherit')""")
    db.execute("""INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number,morphology,gloss_en)
        VALUES ('DEU',32,8,2,'עֶלְיוֹן','H5945','HAamsa','Most High')""")
    # LXX verse + words
    db.execute("""INSERT INTO verses_lxx (book,chapter,verse,greek_text,transliteration)
        VALUES ('DEU',32,8,'ὅτε διεμέριζεν ὁ ὕψιστος ἔθνη','hote diemirizen ho hypsistos ethne')""")
    db.execute("""INSERT INTO words_lxx (book,chapter,verse,word_position,greek_word,lxx_strongs_number,morphology,gloss_en)
        VALUES ('DEU',32,8,1,'ὅτε','G3753','C','when')""")
    # Verse map
    db.execute("""INSERT INTO verse_map (mt_book,mt_chapter,mt_verse,lxx_book,lxx_chapter,lxx_verse,confidence,mapping_type)
        VALUES ('DEU',32,8,'DEU',32,8,'certain','identity')""")
    # Translations
    db.execute("""INSERT INTO verses_translations (book,chapter,verse,translation_id,language,verse_text)
        VALUES ('DEU',32,8,'KJV','en','When the most High divided to the nations their inheritance')""")
    db.execute("""INSERT INTO verses_translations (book,chapter,verse,translation_id,language,verse_text)
        VALUES ('DEU',32,8,'BG','pl','Gdy Najwyższy rozdzielał narody')""")
    # Divergence
    db.execute("""INSERT INTO divergences (reference,category,mt_reading,lxx_reading,scholarly_consensus)
        VALUES ('DEU.32.8','divine_council','sons of Israel','angels of God','LXX original')""")
    db.commit()


def test_parallel_lookup_full(db):
    _seed_full_data(db)
    result = parallel_lookup("Deut 32:8", db)

    assert result["reference"]["book"] == "DEU"
    assert result["reference"]["chapter"] == 32
    assert result["reference"]["verse"] == 8
    assert result["mt"] is not None
    assert "עֶלְיוֹן" in result["mt"]["hebrew"]
    assert len(result["mt"]["words"]) == 2
    assert result["mt"]["words"][0]["strongs"] == "H5157"
    assert result["lxx"] is not None
    assert result["lxx"]["confidence"] == "certain"
    assert len(result["lxx"]["words"]) == 1
    assert len(result["translations"]) == 2
    assert result["divergence"] is not None
    assert result["divergence"]["category"] == "divine_council"


def test_parallel_lookup_no_divergence(db):
    """Verse without divergence returns divergence=None."""
    db.execute("""INSERT INTO book_names (book_id, name_en, abbrev_en, total_chapters)
        VALUES ('GEN', 'Genesis', 'Gen', 50)""")
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',1,1,'test')")
    db.execute("INSERT INTO verses_lxx (book,chapter,verse,greek_text) VALUES ('GEN',1,1,'test')")
    db.execute("""INSERT INTO verse_map (mt_book,mt_chapter,mt_verse,lxx_book,lxx_chapter,lxx_verse,confidence,mapping_type)
        VALUES ('GEN',1,1,'GEN',1,1,'certain','identity')""")
    db.commit()

    result = parallel_lookup("Gen 1:1", db)
    assert result["divergence"] is None
    assert result["mt"] is not None
    assert result["lxx"] is not None


def test_parallel_lookup_unmapped_lxx(db):
    """Unmapped verse returns lxx=None with unmapped_note."""
    db.execute("""INSERT INTO book_names (book_id, name_en, abbrev_en, total_chapters)
        VALUES ('GEN', 'Genesis', 'Gen', 50)""")
    db.execute("INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('GEN',50,26,'test')")
    # No verse_map entry at all
    db.commit()

    result = parallel_lookup("Gen 50:26", db)
    assert result["lxx"] is None
    assert "unmapped_note" in result


def test_parallel_lookup_polish(db):
    """lang='pl' should use Polish fields where available."""
    _seed_full_data(db)
    # Add Polish reading to divergence
    db.execute("""UPDATE divergences SET mt_reading_pl='synów Izraela', lxx_reading_pl='aniołów Bożych'
                  WHERE reference='DEU.32.8'""")
    db.commit()

    result = parallel_lookup("Deut 32:8", db, lang="pl")
    # Polish readings should be present
    assert result["divergence"]["mt_reading_pl"] == "synów Izraela"
