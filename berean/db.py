"""
berean/db.py — Database connection and schema management.

SQLite is used as the storage backend. The schema covers:
  - book_names       : canonical book metadata (names, abbreviations, ordering)
  - verses_mt        : full verse text from the Masoretic Text (Hebrew OT)
  - words_mt         : word-level MT data with morphology and Strong's numbers
  - verses_lxx       : full verse text from the Septuagint (Greek OT)
  - words_lxx        : word-level LXX data with morphology and Strong's numbers
  - verses_translations : English / Polish verse translations
  - verse_map        : correspondence table between MT and LXX versification
  - divergences      : catalogue of textual differences between MT and LXX

All tables use CREATE IF NOT EXISTS so this module is safe to call on startup
even when the database already exists and is fully populated.
"""

import sqlite3
from pathlib import Path

from berean import config


def get_connection(db_path=None) -> sqlite3.Connection:
    """
    Open (or create) an SQLite database at *db_path* and return the connection.

    Using sqlite3.Row as the row_factory means query results behave like both
    tuples AND dicts — you can access columns by name (row["book"]) or index (row[0]).

    If db_path is None the function uses config.DB_PATH so callers don't need to
    know the configured path.
    """
    if db_path is None:
        db_path = config.DB_PATH

    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # WAL mode: readers never block writers and vice versa.
    conn.execute("PRAGMA journal_mode=WAL")
    # Wait up to 5 s before raising "database is locked" — covers the brief
    # window when a batch job holds the single write lock between commits.
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _run_migrations(conn: sqlite3.Connection) -> None:
    """Run schema migrations before CREATE TABLE statements.

    Each migration is a try/except ALTER TABLE — safe to re-run because
    adding a column that already exists raises an error we silently catch.
    Must run BEFORE create_tables() so that indexes on new columns don't fail.
    """
    _migrations = [
        "ALTER TABLE chat_messages ADD COLUMN conversation_id INTEGER REFERENCES conversations(id) ON DELETE CASCADE",
    ]
    for sql in _migrations:
        try:
            conn.execute(sql)
            conn.commit()
        except Exception:
            pass  # Column already exists — safe to ignore


def create_tables(conn: sqlite3.Connection) -> None:
    """
    Create all application tables and indexes if they don't already exist.

    Executed as a single transaction: either everything succeeds or nothing changes.
    Safe to call repeatedly — all statements use IF NOT EXISTS.
    """
    conn.executescript("""
        -- ── Book metadata ────────────────────────────────────────────────────
        -- One row per biblical book. Stores names in all four languages used by
        -- the app, plus canonical ordering in both the MT and LXX canons.
        CREATE TABLE IF NOT EXISTS book_names (
            book_id         TEXT PRIMARY KEY,
            name_en         TEXT,
            name_pl         TEXT,
            name_he         TEXT,
            name_gr         TEXT,
            abbrev_en       TEXT,
            abbrev_pl       TEXT,
            mt_order        INTEGER,   -- ordering in Hebrew Bible / Protestant OT
            lxx_order       INTEGER,   -- ordering in Septuagint
            total_chapters  INTEGER
        );

        -- ── Masoretic Text verses ─────────────────────────────────────────────
        -- One row per MT verse. Stores the full Hebrew text in two forms:
        -- with cantillation marks (trop) and without (plain consonantal / voweled).
        CREATE TABLE IF NOT EXISTS verses_mt (
            id                          INTEGER PRIMARY KEY,
            book                        TEXT,
            chapter                     INTEGER,
            verse                       INTEGER,
            hebrew_text                 TEXT,               -- without cantillation
            hebrew_text_cantillation    TEXT,               -- with full trop marks
            transliteration             TEXT,
            UNIQUE(book, chapter, verse)
        );

        -- ── Masoretic Text word analysis ─────────────────────────────────────
        -- One row per word token within an MT verse.
        -- word_position is 1-based so it can be used to reconstruct word order.
        CREATE TABLE IF NOT EXISTS words_mt (
            id              INTEGER PRIMARY KEY,
            book            TEXT,
            chapter         INTEGER,
            verse           INTEGER,
            word_position   INTEGER,    -- position within the verse (1-based)
            hebrew_word     TEXT,
            transliteration TEXT,
            strongs_number  TEXT,       -- e.g. "H1254" for bara (create)
            morphology      TEXT,       -- encoded morphology tag from morphHB
            gloss_en        TEXT,
            gloss_pl        TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_words_mt_ref     ON words_mt(book, chapter, verse);
        CREATE INDEX IF NOT EXISTS idx_words_mt_strongs ON words_mt(strongs_number);

        -- ── Septuagint verses ─────────────────────────────────────────────────
        -- One row per LXX verse. The versification sometimes differs from MT
        -- (e.g. Psalms, Jeremiah) — verse_map stores the correspondence.
        CREATE TABLE IF NOT EXISTS verses_lxx (
            id              INTEGER PRIMARY KEY,
            book            TEXT,
            chapter         INTEGER,
            verse           INTEGER,
            greek_text      TEXT,
            transliteration TEXT,
            UNIQUE(book, chapter, verse)
        );

        -- ── Septuagint word analysis ──────────────────────────────────────────
        -- One row per word token within an LXX verse.
        CREATE TABLE IF NOT EXISTS words_lxx (
            id                  INTEGER PRIMARY KEY,
            book                TEXT,
            chapter             INTEGER,
            verse               INTEGER,
            word_position       INTEGER,
            greek_word          TEXT,
            transliteration     TEXT,
            lxx_strongs_number  TEXT,   -- LXX-specific Strong's numbering (not same as Hebrew)
            morphology          TEXT,
            gloss_en            TEXT,
            gloss_pl            TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_words_lxx_ref     ON words_lxx(book, chapter, verse);
        CREATE INDEX IF NOT EXISTS idx_words_lxx_strongs ON words_lxx(lxx_strongs_number);

        -- ── Verse translations ────────────────────────────────────────────────
        -- Stores any number of English / Polish translations, keyed by translation_id
        -- (e.g. "kjv", "esv", "ubg", "bw"). One row per verse per translation.
        CREATE TABLE IF NOT EXISTS verses_translations (
            id              INTEGER PRIMARY KEY,
            book            TEXT,
            chapter         INTEGER,
            verse           INTEGER,
            translation_id  TEXT,
            language        TEXT,       -- ISO 639-1: "en" or "pl"
            verse_text      TEXT,
            UNIQUE(book, chapter, verse, translation_id)
        );
        CREATE INDEX IF NOT EXISTS idx_translations_ref ON verses_translations(book, chapter, verse);

        -- ── MT–LXX verse mapping ──────────────────────────────────────────────
        -- Explicit correspondence table for verses whose numbering differs between
        -- the Masoretic Text and the Septuagint. Covers split verses, merged verses,
        -- and books with structural differences (e.g. Jeremiah, Psalms, Daniel).
        CREATE TABLE IF NOT EXISTS verse_map (
            id              INTEGER PRIMARY KEY,
            mt_book         TEXT,
            mt_chapter      INTEGER,
            mt_verse        INTEGER,
            lxx_book        TEXT,
            lxx_chapter     INTEGER,
            lxx_verse       INTEGER,
            confidence      TEXT,       -- "certain", "probable", "uncertain"
            mapping_type    TEXT,       -- "1:1", "1:2", "2:1", "missing", etc.
            notes           TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_verse_map_mt  ON verse_map(mt_book, mt_chapter, mt_verse);
        CREATE INDEX IF NOT EXISTS idx_verse_map_lxx ON verse_map(lxx_book, lxx_chapter, lxx_verse);

        -- ── Textual divergences catalogue ─────────────────────────────────────
        -- Each row documents a specific place where MT and LXX (and optionally
        -- DSS, Targum, Samaritan Pentateuch) read differently. Includes scholarly
        -- consensus and notes in both English and Polish for bilingual display.
        CREATE TABLE IF NOT EXISTS divergences (
            id                      INTEGER PRIMARY KEY,
            reference               TEXT,       -- e.g. "Gen 1:1" or "Ps 22:2"
            category                TEXT,       -- e.g. "addition", "omission", "variant"
            mt_reading              TEXT,
            mt_reading_pl           TEXT,
            lxx_reading             TEXT,
            lxx_reading_pl          TEXT,
            dss_witness             TEXT,       -- Dead Sea Scrolls evidence
            targum_reading          TEXT,
            sp_reading              TEXT,       -- Samaritan Pentateuch
            nt_citation             TEXT,       -- NT quote of this passage (if any)
            nt_follows              TEXT,       -- "mt", "lxx", "neither", "both"
            scholarly_consensus     TEXT,
            scholarly_consensus_pl  TEXT,
            notes                   TEXT,
            notes_pl                TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_divergences_ref ON divergences(reference);
        CREATE INDEX IF NOT EXISTS idx_divergences_cat ON divergences(category);

        -- ── Hebrew–Greek word alignment (CATSS) ─────────────────────────────
        -- Word-level alignment between MT Hebrew and LXX Greek from the
        -- CATSS (Computer Assisted Tools for Septuagint Studies) project.
        -- Each row maps one Hebrew word to its Greek equivalent in a verse.
        CREATE TABLE IF NOT EXISTS hebrew_greek_alignment (
            id INTEGER PRIMARY KEY,
            book TEXT,
            chapter INTEGER,
            verse INTEGER,
            word_position INTEGER,
            hebrew_word TEXT,
            hebrew_strongs TEXT,
            greek_word TEXT,
            greek_strongs TEXT,
            alignment_type TEXT,
            confidence TEXT DEFAULT 'parsed',
            notes TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_alignment_hebrew ON hebrew_greek_alignment(hebrew_strongs);
        CREATE INDEX IF NOT EXISTS idx_alignment_greek ON hebrew_greek_alignment(greek_strongs);
        CREATE INDEX IF NOT EXISTS idx_alignment_ref ON hebrew_greek_alignment(book, chapter, verse);
        CREATE INDEX IF NOT EXISTS idx_alignment_hebrew_word ON hebrew_greek_alignment(hebrew_word);
        CREATE INDEX IF NOT EXISTS idx_alignment_greek_word ON hebrew_greek_alignment(greek_word);

        -- ── Claims Testing Framework ─────────────────────────────────────────
        -- Tracks research claims, which passages are relevant to each claim,
        -- and whether those passages have actually been examined. The
        -- "self-research honesty module" — catches lazy thinking by flagging
        -- claims where a verdict was declared but fewer than half the
        -- relevant passages were examined.
        CREATE TABLE IF NOT EXISTS claims (
            id INTEGER PRIMARY KEY,
            claim TEXT NOT NULL,
            category TEXT,
            origin TEXT,
            status TEXT DEFAULT 'untested',
            methodology TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS claim_coverage (
            id INTEGER PRIMARY KEY,
            claim_id INTEGER REFERENCES claims(id),
            reference TEXT,
            relevance TEXT,
            examined INTEGER DEFAULT 0,
            result TEXT,
            notes TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_claim_coverage_claim ON claim_coverage(claim_id);

        CREATE TABLE IF NOT EXISTS claim_examination (
            id INTEGER PRIMARY KEY,
            claim_id INTEGER REFERENCES claims(id),
            reference TEXT,
            evidence_type TEXT,
            direction TEXT,
            analysis TEXT,
            strength TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_claim_exam_claim ON claim_examination(claim_id);

        -- ── Document storage (RAG) ─────────────────────────────────────────
        -- Uploaded documents (PDF, DOCX, TXT, MD, HTML) with extracted text.
        -- Chunks are embedded with all-MiniLM-L6-v2 for semantic search.
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY,
            workspace_id INTEGER DEFAULT 1,
            title TEXT NOT NULL,
            filename TEXT,
            doc_type TEXT,
            source TEXT,
            content_text TEXT,
            page_count INTEGER,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            tags TEXT
        );

        CREATE TABLE IF NOT EXISTS document_chunks (
            id INTEGER PRIMARY KEY,
            document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
            chunk_index INTEGER,
            chunk_text TEXT,
            page_number INTEGER,
            embedding BLOB
        );
        CREATE INDEX IF NOT EXISTS idx_doc_chunks_doc ON document_chunks(document_id);

        -- ── Chat conversations and messages ─────────────────────────────────
        -- Each conversation is a short thread (max 5 user questions) within
        -- a workspace.  After 5 questions the UI forces a new conversation
        -- to keep context fresh and avoid hallucination drift.
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY,
            workspace_id INTEGER DEFAULT 1,
            title TEXT,             -- auto-generated from first user message
            user_turns INTEGER DEFAULT 0,  -- count of user messages (max 5)
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_conversations_ws ON conversations(workspace_id, updated_at);

        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY,
            conversation_id INTEGER REFERENCES conversations(id) ON DELETE CASCADE,
            workspace_id INTEGER DEFAULT 1,
            role TEXT,              -- "user" or "assistant"
            content TEXT,
            citations TEXT,         -- JSON array of parsed citation markers
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_chat_messages_conv ON chat_messages(conversation_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_chat_messages_ws ON chat_messages(workspace_id, created_at);

        -- ── Investigation Canvas ─────────────────────────────────────────────
        -- Workspaces group canvas nodes for different research projects.
        CREATE TABLE IF NOT EXISTS workspaces (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            workspace_type TEXT DEFAULT 'general',  -- "biblical", "investigation", "general"
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        -- Canvas nodes: draggable cards on the investigation canvas.
        -- Each node has a type, position, size, and JSON content payload.
        CREATE TABLE IF NOT EXISTS canvas_nodes (
            id INTEGER PRIMARY KEY,
            workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE,
            node_type TEXT NOT NULL,  -- "verse", "document", "note", "divergence", "atc", "entity"
            reference_id TEXT,        -- verse ref, document id, entity id
            x REAL NOT NULL DEFAULT 100,
            y REAL NOT NULL DEFAULT 100,
            width REAL DEFAULT 280,
            height REAL DEFAULT 200,
            content TEXT NOT NULL,    -- JSON: {title, body, extra...}
            color TEXT DEFAULT '#ffffff',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_canvas_nodes_ws ON canvas_nodes(workspace_id);

        -- Canvas connections: directed edges between nodes.
        CREATE TABLE IF NOT EXISTS canvas_connections (
            id INTEGER PRIMARY KEY,
            workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE,
            from_node_id INTEGER REFERENCES canvas_nodes(id) ON DELETE CASCADE,
            to_node_id INTEGER REFERENCES canvas_nodes(id) ON DELETE CASCADE,
            label TEXT,
            color TEXT DEFAULT '#cc0000'
        );
        CREATE INDEX IF NOT EXISTS idx_canvas_conn_ws ON canvas_connections(workspace_id);

        -- ── Discovery seen (Serendipity Engine) ──────────────────────────────
        -- Tracks which cross-dataset discovery results the user has dismissed
        -- so they won't appear again in future discovery runs.
        CREATE TABLE IF NOT EXISTS discovery_seen (
            id INTEGER PRIMARY KEY,
            workspace_id INTEGER DEFAULT 1,
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_discovery_seen
            ON discovery_seen(workspace_id, source_type, source_id);

        -- Insert default workspace if none exists
        INSERT OR IGNORE INTO workspaces (id, name, workspace_type, description)
        VALUES (1, 'Biblical Research', 'biblical', 'Default workspace for biblical textual criticism');
    """)



def get_db() -> sqlite3.Connection:
    """
    Convenience function: open the application's main database, ensure the schema
    exists, and return the connection.

    Ensures the parent directory exists so SQLITE_DIR doesn't need to be created
    manually before first use.
    """
    # Make sure data/sqlite/ exists before SQLite tries to open the file there
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = get_connection(config.DB_PATH)
    _run_migrations(conn)  # Must run BEFORE create_tables for new column indexes
    create_tables(conn)
    return conn
