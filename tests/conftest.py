"""
tests/conftest.py — Shared pytest fixtures.

pytest automatically discovers and loads this file before any test module runs.
Fixtures defined here are available to all tests in the tests/ directory without
any explicit import — pytest injects them by parameter name.
"""

import pytest
import sqlite3
from berean.db import create_tables


@pytest.fixture
def db():
    """
    In-memory SQLite database with all Berean tables.

    Uses ":memory:" so nothing is written to disk and the database is destroyed
    when the connection closes. Fast and isolated — ideal for unit tests.
    """
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    create_tables(conn)
    yield conn
    conn.close()


@pytest.fixture
def tmp_db(tmp_path):
    """
    File-based SQLite database for tests that need a real file path.

    tmp_path is a pytest built-in fixture that provides a temporary directory
    unique to each test invocation. The database is automatically cleaned up
    after the test session ends.
    """
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    create_tables(conn)
    yield conn
    conn.close()


@pytest.fixture
def client_with_data():
    """TestClient with a seeded in-memory DB injected via FastAPI dependency override.

    Uses check_same_thread=False so the connection can be shared across FastAPI's
    thread pool (sync route handlers run in worker threads).
    """
    import sqlite3
    from fastapi.testclient import TestClient
    from berean.api.server import app, get_db_conn
    from berean.db import create_tables

    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    create_tables(conn)

    # Seed minimal data
    conn.execute("""INSERT INTO book_names (book_id,name_en,name_pl,abbrev_en,abbrev_pl,total_chapters)
                  VALUES ('DEU','Deuteronomy','Księga Powtórzonego Prawa','Deut','Pwt',34)""")
    conn.execute("""INSERT INTO verses_mt (book,chapter,verse,hebrew_text) VALUES ('DEU',32,8,'test hebrew')""")
    conn.execute("""INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number,gloss_en)
                  VALUES ('DEU',32,8,1,'test','H5157','to inherit')""")
    conn.execute("""INSERT INTO verses_lxx (book,chapter,verse,greek_text) VALUES ('DEU',32,8,'test greek')""")
    conn.execute("""INSERT INTO words_lxx (book,chapter,verse,word_position,greek_word,lxx_strongs_number,gloss_en)
                  VALUES ('DEU',32,8,1,'test','G3753','when')""")
    conn.execute("""INSERT INTO verse_map (mt_book,mt_chapter,mt_verse,lxx_book,lxx_chapter,lxx_verse,confidence,mapping_type)
                  VALUES ('DEU',32,8,'DEU',32,8,'certain','identity')""")
    conn.execute("""INSERT INTO verses_translations (book,chapter,verse,translation_id,language,verse_text)
                  VALUES ('DEU',32,8,'KJV','en','When the most High divided...')""")
    conn.execute("""INSERT INTO divergences (reference,category,mt_reading,lxx_reading,scholarly_consensus)
                  VALUES ('DEU.32.8','divine_council','sons of Israel','angels of God','LXX original')""")

    # Seed word data for word study and claims tests
    conn.execute("""INSERT INTO verses_mt (book,chapter,verse,hebrew_text)
                  VALUES ('GEN',1,1,'test genesis hebrew')""")
    conn.execute("""INSERT INTO words_mt (book,chapter,verse,word_position,hebrew_word,strongs_number,gloss_en)
                  VALUES ('GEN',1,1,3,'אלהים','H430','God')""")
    conn.execute("""INSERT INTO verses_lxx (book,chapter,verse,greek_text)
                  VALUES ('GEN',1,1,'test genesis greek')""")
    conn.execute("""INSERT INTO words_lxx (book,chapter,verse,word_position,greek_word,lxx_strongs_number,gloss_en)
                  VALUES ('GEN',1,1,4,'θεός','G2316','God')""")
    conn.execute("""INSERT INTO hebrew_greek_alignment
                  (book,chapter,verse,word_position,hebrew_word,hebrew_strongs,greek_word,greek_strongs,alignment_type,confidence)
                  VALUES ('GEN',1,1,3,'אלהים','H430','θεός','G2316','equivalent','verified')""")
    conn.commit()

    def override_db():
        yield conn

    app.dependency_overrides[get_db_conn] = override_db
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()
    conn.close()
