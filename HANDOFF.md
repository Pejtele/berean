# Berean Project Handoff

**Date:** 2026-03-30
**Last session:** Claude Code (Opus 4.6)
**Project root:** `/home/pejtele/Projects/Berean`

---

## What Is Berean?

Bible Evidence & Research Analysis Network — a local-first Python tool for
parallel textual analysis across the Masoretic Text (MT), Septuagint (LXX),
Dead Sea Scrolls (DSS) witnesses, and English/Polish translations.

The owner is an independent Bible researcher in Poland who studies MT/LXX
textual divergences (e.g., Deuteronomy 32:8 "sons of God" variants).
Polish is a first-class language throughout the UI, glosses, and chat.

---

## Architecture at a Glance

```
┌─────────────────────────────────────────────────────┐
│  Vanilla JS SPA (app.js ~3 000 lines)               │
│  3-column: Sidebar | Workspace | Chat                │
├─────────────────────────────────────────────────────┤
│  FastAPI (server.py, ~50 endpoints)                  │
│  Uvicorn on localhost:8000                           │
├─────────────────────────────────────────────────────┤
│  SQLite (WAL mode, busy_timeout=5000)                │
│  20 tables, ~1.1 M rows                              │
├─────────────────────────────────────────────────────┤
│  Local LLM via Ollama (qwen3:8b default)             │
│  sentence-transformers for embeddings                │
└─────────────────────────────────────────────────────┘
```

**Stack:** Python 3.11+ · FastAPI · SQLite WAL · vanilla JS · Ollama/LM Studio · sentence-transformers

---

## Quick Start

```bash
cd /home/pejtele/Projects/Berean
source venv/bin/activate        # venv already exists
berean ingest all               # downloads source repos + builds DB (~5 min)
berean serve                    # http://localhost:8000
```

The database at `data/sqlite/berean.db` is already fully ingested — you can
skip `ingest all` and go straight to `berean serve`.

---

## Directory Map

```
berean/
  api/server.py          FastAPI endpoints (~800 lines, 50+ routes)
  cli/main.py            Click CLI (berean ingest, berean serve)
  config.py              Loads config.toml, exports all settings
  db.py                  Schema, migrations, get_connection(), get_db()
  core/
    parallel.py          Primary lookup: parallel MT/LXX/translations
    chapter.py           Full chapter reader (used by Reader tab)
    wordstudy.py         word_study(), reverse_map(), concept_study()
    divergence.py        Divergence index queries
    chat.py              LLM chat with grounded context + streaming
    documents.py         Document upload, chunking, RAG search
    discovery.py         Serendipity engine (cross-dataset surfacing)
    canvas.py            Investigation canvas (nodes, connections)
    atc.py               ATC corpus queries (external RAG DB)
    embeddings.py        Semantic embeddings (all-MiniLM-L6-v2)
    reference.py         Bible reference parser
  ingest/
    download.py          git clone source repositories
    book_names.py        49 books with names in 4 languages
    mt.py                Parse morphHB (Open Scriptures Hebrew Bible)
    lxx.py               Parse LXX Rahlfs-1935 CSV
    translations.py      Parse KJV, Biblia Gdanska, Brenton
    verse_map.py         Build MT <-> LXX correspondence
    catss.py             CATSS Hebrew-Greek word alignment (310K pairs)
    glosses.py           Apply Strong's glosses to word tokens
    divergences.py       Load seed divergence JSON
    betacode.py          Betacode -> Unicode conversion
  investigate/
    claims.py            Claims testing framework
  static/
    index.html           Web UI shell (502 lines)
    app.js               All frontend logic (2963 lines)
    style.css            All styles (3019 lines)
scripts/
  batch_translate_glosses.py   Batch Polish gloss translation via Ollama
data/
  seeds/                 Committed JSON (book_names, divergences, concepts, claims)
  sources/               Git-ignored raw repos (morphhb, lxx-rahlfs, open-bibles, etc.)
  sqlite/berean.db       Main database (git-ignored, ~210 MB)
  atc/atc.db             ATC corpus (Darwin articles, separate machine origin)
config.toml              Runtime config (LLM, paths, discovery, server)
tests/                   28 test files (pytest, mark integration for data-dependent)
```

---

## Database (SQLite, WAL mode)

### Tables and Current Row Counts

| Table | Rows | Purpose |
|-------|------|---------|
| `book_names` | 49 | Canonical books (4 languages, MT/LXX ordering) |
| `verses_mt` | 23,213 | Masoretic Text verses (Hebrew) |
| `words_mt` | 305,507 | MT word tokens (Hebrew, Strong's, morphology, glosses) |
| `verses_lxx` | 21,537 | Septuagint verses (Greek) |
| `words_lxx` | 436,753 | LXX word tokens (Greek, Strong's, morphology, glosses) |
| `verses_translations` | 73,056 | KJV, Biblia Gdanska, Brenton texts |
| `verse_map` | 23,213 | MT <-> LXX verse correspondence |
| `divergences` | 13 | Known MT/LXX textual divergences (seed) |
| `hebrew_greek_alignment` | 310,290 | CATSS word-level alignment |
| `claims` | 3 | Research claims (example seeds) |
| `documents` | 0 | User-uploaded docs (PDF/DOCX/TXT) |
| `conversations` | 1 | Chat conversation threads |
| `chat_messages` | 4 | Chat messages with citations |
| `workspaces` | 2 | Canvas workspaces |
| `canvas_nodes` | 2 | Canvas nodes |
| `discovery_seen` | — | Dismissed serendipity discoveries |

### Connection Pattern

```python
# At startup (once):
get_db()  # runs migrations + CREATE TABLE IF NOT EXISTS

# Per request (lightweight, no DDL):
get_connection(DB_PATH)  # opens conn with WAL + busy_timeout=5000
```

This separation is critical — running `create_tables()` per request caused
constant write contention with the batch translation script.

---

## Web UI — Five Tabs

1. **Reader** — Chapter-by-chapter display with MT Hebrew, LXX Greek, and 3
   translation rows (BG, KJV, Brenton). Words are clickable for tooltips
   showing Strong's, morphology, and glosses. Keyboard nav (left/right arrows).

2. **Parallel Lookup** — Single-verse deep dive: MT + LXX side by side,
   divergence panel, divergence browser table with category/DSS filters.

3. **Word Study** — Strong's number lookup (all occurrences + passages),
   reverse-map (Hebrew -> Greek translation frequency), concept browser.
   Paginated results.

4. **Claims** — Research claims testing framework. Create claims, add
   coverage (relevant passages), examine evidence (supports/contradicts/neutral),
   track testing status.

5. **Canvas** — Investigation canvas (inspired by thewebb.io). Draggable
   nodes with connections. Pin verses, words, divergences, documents from
   any tab. Zoom with Ctrl+wheel, pan by dragging empty space.

**Chat panel** (right side) — Research Assistant powered by local Ollama LLM.
Grounded in Berean data (verses, words, documents, ATC corpus). 5-turn
conversation limit per thread. Streaming responses via SSE.

**Sidebar** (left) — Bible navigator (book/chapter quick-jump), document
manager (upload/search), divergence index.

**Serendipity engine** — Background discovery of cross-dataset connections
triggered by user actions (verse lookups, word studies). Shows badges in
the discoveries panel below chat.

---

## LLM Configuration

```toml
# config.toml [llm] section
provider = "local"
base_url = "http://localhost:11434/v1"   # Ollama
model = "qwen3:8b"
```

Available models on this machine (Ollama):
- `qwen3:8b` (default for chat — thinking model)
- `qwen3:32b-q4_K_M` (larger, better quality)
- `huihui_ai/mistral-small-abliterated:24b` (non-thinking, used for batch gloss translation)
- `qwen2.5-coder:32b`
- `dolphin3-r1-abliterated:24b`

GPU: NVIDIA RTX 3090 (24 GB VRAM)

---

## What's Running Right Now

### Batch Polish Gloss Translation (PID 110536)
```
Script:  scripts/batch_translate_glosses.py --table both
Model:   huihui_ai/mistral-small-abliterated:24b-instruct-2501-q4_K_M
Log:     logs/gloss_translation.log
```

**Progress (as of handoff):**
- MT Hebrew glosses: **5,990 / 9,508** distinct Strong's numbers translated
- LXX Greek glosses: **0 / 3,670** (MT runs first, LXX next)
- Safe to interrupt (commits every 20 rows, idempotent resume)

### Preview Server
- Started via `.claude/launch.json` config (`berean-dev`)
- Port 8000, autoPort: false

---

## Uncommitted Changes (since last commit `835f426`)

These changes are staged but not committed:

| File | What Changed |
|------|-------------|
| `berean/db.py` | Added `PRAGMA busy_timeout=5000` to `get_connection()` |
| `berean/api/server.py` | Moved schema init to `@app.on_event("startup")`; per-request `get_db_conn()` uses lightweight `get_connection()` instead of `get_db()` |
| `berean/static/index.html` | Added dedicated "New Chat" button (+) and changed trash icon to clock (History); added `chat-new-btn` |
| `berean/static/app.js` | New chat button handler; canvas pan (LMB drag on empty space); Ctrl+wheel zoom toward cursor; conversation picker z-index/positioning fix |
| `berean/static/style.css` | `.canvas-container` cursor: grab/grabbing for pan; `.canvas-container.panning` state; `.reader-trans-container` for BG/KJV/Brenton stacking |
| `berean/ingest/translations.py` | Added Biblia Gdanska (BG) translation support |
| `berean/core/wordstudy.py` | Extended word study functions |
| `scripts/batch_translate_glosses.py` | Added WAL + busy_timeout pragmas |
| `.claude/launch.json` | Preview server config (autoPort: false) |

**Untracked files:** `.claude/`, `data/atc/`, `data/berean.db` (stale 0-byte),
`logs/`, `scripts/`

---

## Known Issues & Pending Work

### Bugs to Fix
- **Workspace "+" button** — The workspace-new button in the top bar creates
  an inline input but the user reported it doesn't work. The code at app.js
  line ~2850 looks correct (creates input, POSTs to `/api/workspaces`). May
  need debugging with browser console.

### Features In Progress
- **Polish gloss translation** — Batch job running now. After MT finishes,
  LXX auto-starts. ~3,500 MT glosses + all 3,670 LXX remain.

### Planned Features (from user conversations)
- **Resizable panels** — User asked for drag-to-resize left/right panels.
  Resize handles exist in CSS/HTML but may not be fully wired.
- **ATC RAG refactor** — `core/atc.py` works but `search.py` on the ATC
  server needs refactoring to return structured data.
- **Polish LXX text** — biblia-online.pl has Polish interlinear Septuagint.
  User wants to explore scraping (ToS not yet checked).
- **CATSS match rate improvement** — Hebrew 99.7% after fixes, Greek 64%.
  Multi-word phrase matching needed for remaining Greek gaps.
- **Interlinear English glosses** — Show glosses above Hebrew/Greek in Reader.
- **Desktop shortcut** — Quick launcher to start server + open browser.
- **Chat history viewer** — Browse/resume past conversations (partially
  implemented via conversation picker).

---

## API Endpoints (Complete)

### Bible Data
```
GET  /api/lookup/{reference}         Parallel MT/LXX/translations + divergence
GET  /api/books                      List OT books with chapter counts
GET  /api/chapter/{book}/{chapter}   Full chapter (Reader tab data)
GET  /api/divergences                List divergences (filter: category, has_dss)
GET  /api/divergence/{reference}     Single divergence detail
GET  /api/stats                      Divergence statistics
```

### Word Study
```
GET  /api/word/{strongs}             Occurrences of a Strong's number (paginated)
GET  /api/reverse-map/{strongs}      Hebrew -> Greek translation map
GET  /api/word-search                Full-text search in glosses
GET  /api/concepts                   List named concepts
GET  /api/concept/{name}             Concept study (aggregated)
```

### Claims
```
GET  /api/claims                     List claims (filter: status)
GET  /api/claims/undertested         Under-examined claims
GET  /api/claims/{id}                Claim detail + coverage + examinations
GET  /api/claims/{id}/coverage       Coverage report
POST /api/claims                     Create claim
POST /api/claims/{id}/coverage       Add passage coverage
POST /api/claims/{id}/auto-coverage  Auto-populate from search terms
POST /api/claims/{id}/examine        Record examination
```

### Documents & ATC
```
POST /api/documents/upload           Upload PDF/DOCX/TXT/MD/HTML
GET  /api/documents                  List documents
GET  /api/documents/{id}             Document detail
GET  /api/documents/stats            Document stats
POST /api/documents/search           Semantic search
DEL  /api/documents/{id}             Delete
GET  /api/atc                        ATC corpus semantic search
GET  /api/atc/stats                  ATC stats
GET  /api/atc/verse/{reference}      Check if ATC covers a verse
```

### Chat
```
GET  /api/chat/status                LLM availability check
POST /api/chat                       Non-streaming chat (5-turn limit)
GET  /api/chat/stream                Streaming chat (SSE)
GET  /api/conversations              List conversations
GET  /api/conversations/{id}/messages  Get conversation thread
DEL  /api/conversations/{id}         Delete conversation
GET  /api/chat/history               Legacy: latest messages
DEL  /api/chat/history               Clear all conversations
```

### Canvas & Workspaces
```
GET  /api/workspaces                 List workspaces
POST /api/workspaces                 Create workspace
DEL  /api/workspaces/{id}            Delete workspace
GET  /api/canvas/{ws}/nodes          Get all nodes + connections
POST /api/canvas/{ws}/nodes          Create node
PUT  /api/canvas/{ws}/nodes/{id}     Update node
DEL  /api/canvas/{ws}/nodes/{id}     Delete node
POST /api/canvas/{ws}/connections    Create connection
DEL  /api/canvas/{ws}/connections/{id}  Delete connection
```

### Discovery
```
POST /api/discover                   Run cross-dataset discovery
POST /api/discover/dismiss           Dismiss a discovery
```

---

## Testing

```bash
pytest                          # 28 test files, unit tests
pytest -m integration           # Requires ingested DB
pytest tests/test_api.py -v     # API tests specifically
```

---

## Key Design Decisions

1. **SQLite, not Postgres** — Single-user local tool. WAL mode handles
   concurrent reads/writes. Migrate to Postgres at ~500 companies (N/A
   for personal research tool).

2. **Vanilla JS, no framework** — Single `app.js` file. Works, but at
   ~3,000 lines it's getting unwieldy. If a rewrite is ever needed,
   consider Svelte or Preact.

3. **Schema init at startup only** — `create_tables()` is DDL and was
   causing write contention when called per-request. Now runs once in
   FastAPI's `on_event("startup")`.

4. **Non-thinking model for batch translation** — Qwen3's thinking mode
   puts output in the `thinking` field (not `response`), producing empty
   translations. Using `mistral-small-abliterated:24b` (non-thinking)
   for batch work. Qwen3:8b is fine for interactive chat.

5. **CATSS multi-word tokenization** — CATSS aligns Hebrew *phrases*
   (e.g., "את השמים") as single units, but morphHB tokenizes individual
   words. This creates a fundamental mismatch. Current workaround: strip
   affixes and try single-token matching. A phrase-matching approach
   would improve Greek match rate from 64% significantly.

6. **Conversation turn limit (5)** — Prevents context window explosion
   with local models. After 5 user turns, must start a new conversation.

---

## Environment Notes

- **Machine:** Linux Mint, RTX 3090 (24 GB VRAM)
- **Python:** 3.11+ in `venv/`
- **Ollama:** Running at localhost:11434
- **User language preference:** Polish (PL is default in config.toml)
- **Stale file:** `data/berean.db` (0 bytes, wrong path) — real DB is
  at `data/sqlite/berean.db`
