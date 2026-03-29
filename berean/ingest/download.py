"""
berean/ingest/download.py — Download manager for raw source data.

Handles two kinds of sources:
  - Git repositories (.git URLs): shallow-cloned with ``git clone --depth 1``
  - Zip archives (.zip URLs): downloaded via requests, extracted with zipfile

Public API
----------
download_source(url, target_dir)  — fetch one source into target_dir
download_all(sources_dir=None)    — fetch all sources listed in config.SOURCES
"""

import subprocess
import tempfile
import zipfile
from pathlib import Path

import requests

from berean import config


def download_source(url: str, target_dir: Path) -> None:
    """Download or clone a single source into *target_dir*.

    Parameters
    ----------
    url:
        The remote URL.  Must end with ``.git`` (git clone) or ``.zip``
        (HTTP download + extract).
    target_dir:
        Local filesystem path for the resulting data.  If it already exists
        the function prints a skip notice and returns immediately so repeated
        calls are idempotent.

    Raises
    ------
    ValueError
        If the URL is neither a ``.git`` nor a ``.zip`` URL.
    subprocess.CalledProcessError
        If ``git clone`` exits with a non-zero status.
    requests.HTTPError
        If the HTTP download returns a non-2xx status.
    """

    # ── Skip if already present ───────────────────────────────────────────────
    if target_dir.exists():
        print(f"[download] Skipping '{target_dir.name}' — already exists.")
        return

    # ── Git clone ─────────────────────────────────────────────────────────────
    if url.endswith(".git"):
        print(f"[download] Cloning {url} → {target_dir} …")
        subprocess.run(
            ["git", "clone", "--depth", "1", url, str(target_dir)],
            check=True,          # raise CalledProcessError on failure
        )
        print(f"[download] Done cloning '{target_dir.name}'.")
        return

    # ── Zip download + extract ────────────────────────────────────────────────
    if url.endswith(".zip"):
        print(f"[download] Downloading {url} …")
        response = requests.get(url)
        response.raise_for_status()

        # Write the raw bytes to a named temp file so ZipFile can seek into it.
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
            tmp.write(response.content)
            tmp_path = Path(tmp.name)

        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            print(f"[download] Extracting to {target_dir} …")
            with zipfile.ZipFile(tmp_path) as zf:
                zf.extractall(target_dir)
        finally:
            # Clean up temp file regardless of extraction success.
            tmp_path.unlink(missing_ok=True)

        print(f"[download] Done extracting '{target_dir.name}'.")
        return

    # ── Unknown URL scheme ────────────────────────────────────────────────────
    raise ValueError(
        f"Cannot handle URL '{url}': expected a .git or .zip URL."
    )


def download_all(sources_dir: Path = None) -> None:
    """Download every source defined in :data:`berean.config.SOURCES`.

    Parameters
    ----------
    sources_dir:
        Root directory under which each source subdirectory will be created.
        Defaults to :data:`berean.config.SOURCES_DIR` when *None*.
    """

    if sources_dir is None:
        sources_dir = config.SOURCES_DIR

    # Ensure the parent directory exists before we start downloading.
    sources_dir.mkdir(parents=True, exist_ok=True)

    for key, url in config.SOURCES.items():
        # Resolve the local subdirectory for this source key.
        target_dir = sources_dir / config.SOURCE_DIRS[key]
        download_source(url, target_dir)
