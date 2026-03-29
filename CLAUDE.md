# Berean — Bible Evidence & Research Analysis Network

## Purpose
Bible research tool for parallel textual analysis across the Masoretic Text (MT), Septuagint (LXX), and major English/Polish translations.

## Quick Start
```bash
python -m venv venv && source venv/bin/activate
pip install -e .
berean ingest all    # Download and parse all source data
berean serve         # Start web UI at http://localhost:8000
```

## Key Locations
- `berean/core/` — Core lookup and analysis logic
- `berean/ingest/` — Data ingestion scripts
- `berean/api/server.py` — FastAPI server
- `berean/static/` — Web UI (HTML/JS/CSS)
- `data/seeds/` — Hand-curated JSON seed files (committed)
- `data/sources/` — Downloaded raw data (git-ignored)
- `data/sqlite/` — Database (git-ignored, reproduced by `berean ingest all`)
- `config.toml` — User configuration

## Conventions
- All code, comments, variable names in English
- All user-facing output bilingual (English + Polish), selectable via `--lang` / `?lang=`
- Code should be clean and well-commented — explain *why* not just *what*
- Design spec: `docs/superpowers/specs/2026-03-29-berean-phase1-design.md` (in claudecode repo)

## Testing
```bash
pytest                    # Unit tests
pytest -m integration     # Integration tests (requires ingested data)
```
