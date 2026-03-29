"""
berean/config.py — Central configuration module.

Reads config.toml from the project root using Python 3.11's built-in tomllib.
If the file is missing (e.g. first run, CI environment), sensible defaults are used
so the rest of the codebase can always import from this module without worrying
about the file's presence.
"""

import tomllib
from pathlib import Path

# PROJECT_ROOT is the top-level directory of the repository.
# __file__ is berean/config.py, so we go up two levels: berean/ → project root.
PROJECT_ROOT = Path(__file__).parent.parent

# Attempt to load config.toml. Fall back to an empty dict if it doesn't exist.
_config_path = PROJECT_ROOT / "config.toml"
if _config_path.exists():
    with open(_config_path, "rb") as _f:
        # tomllib requires the file to be opened in binary mode ("rb")
        _cfg = tomllib.load(_f)
else:
    _cfg = {}

# ── Path configuration ────────────────────────────────────────────────────────
# data_dir in config is relative; we resolve it against PROJECT_ROOT so it works
# regardless of the working directory when the app is launched.
_raw_data_dir = _cfg.get("paths", {}).get("data_dir", "./data")
DATA_DIR = (PROJECT_ROOT / _raw_data_dir).resolve()

SOURCES_DIR = DATA_DIR / "sources"   # Downloaded raw source files (git-ignored)
SQLITE_DIR  = DATA_DIR / "sqlite"    # SQLite database files (git-ignored)
SEEDS_DIR   = DATA_DIR / "seeds"     # Hand-curated JSON seed files (committed)

# The single database file used by the whole application.
DB_PATH = SQLITE_DIR / "berean.db"

# ── Server configuration ──────────────────────────────────────────────────────
SERVER_HOST = _cfg.get("server", {}).get("host", "127.0.0.1")
SERVER_PORT = int(_cfg.get("server", {}).get("port", 8000))

# ── Defaults ──────────────────────────────────────────────────────────────────
DEFAULT_LANG = _cfg.get("defaults", {}).get("lang", "pl")

# ── Static files ──────────────────────────────────────────────────────────────
# The web UI lives inside the berean package itself so it's always findable.
STATIC_DIR = Path(__file__).parent / "static"

# ── Source definitions ────────────────────────────────────────────────────────
# Maps a short key to the canonical download URL for each textual source.
# Git repos are cloned; .zip URLs are downloaded and extracted.
SOURCES = {
    "morphhb":        "https://github.com/openscriptures/morphhb.git",
    "lxx_rahlfs":     "https://github.com/eliranwong/LXX-Rahlfs-1935.git",
    "open_bibles":    "https://github.com/seven1m/open-bibles.git",
    "hebrew_lexicon": "https://github.com/openscriptures/HebrewLexicon.git",
    "brenton":        "https://ebible.org/Scriptures/eng-Brenton_usfx.zip",
}

# Maps source key → the local subdirectory name under SOURCES_DIR.
# Using lowercase-with-hyphens is conventional for cloned repo directories.
SOURCE_DIRS = {
    "morphhb":        "morphhb",
    "lxx_rahlfs":     "lxx-rahlfs",
    "open_bibles":    "open-bibles",
    "hebrew_lexicon": "hebrew-lexicon",
    "brenton":        "brenton",
}
