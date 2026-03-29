"""
tests/test_download.py — Unit tests for berean.ingest.download.

All network and subprocess calls are mocked so the tests run offline and
never modify the filesystem beyond tmp_path.
"""

from unittest.mock import patch, MagicMock
from pathlib import Path

import pytest

from berean.ingest.download import download_source


# ── Provided test cases ───────────────────────────────────────────────────────

def test_download_source_skips_existing(tmp_path):
    """If target directory already exists, do nothing."""
    target = tmp_path / "morphhb"
    target.mkdir()
    with patch("subprocess.run") as mock_run:
        download_source("https://github.com/openscriptures/morphhb.git", target)
        mock_run.assert_not_called()


def test_download_source_clones_git(tmp_path):
    """Git URLs trigger git clone --depth 1."""
    target = tmp_path / "morphhb"
    with patch("subprocess.run") as mock_run:
        download_source("https://github.com/openscriptures/morphhb.git", target)
        mock_run.assert_called_once()
        args = mock_run.call_args[0][0]
        assert "git" in args
        assert "clone" in args
        assert "--depth" in args


def test_download_source_downloads_zip(tmp_path):
    """Zip URLs trigger HTTP download + extract."""
    target = tmp_path / "brenton"
    with patch("requests.get") as mock_get, \
         patch("zipfile.ZipFile") as mock_zip:
        # Mock the response
        mock_get.return_value.status_code = 200
        mock_get.return_value.content = b"fake zip"

        download_source("https://ebible.org/Scriptures/eng-Brenton_usfx.zip", target)
        mock_get.assert_called_once()


# ── Additional tests ──────────────────────────────────────────────────────────

def test_download_source_git_passes_correct_args(tmp_path):
    """git clone is called with url and str(target_dir) as positional args."""
    target = tmp_path / "repo"
    url = "https://github.com/example/repo.git"
    with patch("subprocess.run") as mock_run:
        download_source(url, target)
        cmd = mock_run.call_args[0][0]
        assert cmd == ["git", "clone", "--depth", "1", url, str(target)]
        # check=True must be passed so errors propagate
        assert mock_run.call_args[1].get("check") is True


def test_download_source_zip_calls_extractall(tmp_path):
    """extractall is called with the target directory."""
    target = tmp_path / "brenton"
    url = "https://ebible.org/Scriptures/eng-Brenton_usfx.zip"

    mock_zf = MagicMock()
    mock_zf.__enter__ = MagicMock(return_value=mock_zf)
    mock_zf.__exit__ = MagicMock(return_value=False)

    with patch("requests.get") as mock_get, \
         patch("zipfile.ZipFile", return_value=mock_zf):
        mock_get.return_value.status_code = 200
        mock_get.return_value.content = b"fake zip data"

        download_source(url, target)

        mock_zf.extractall.assert_called_once_with(target)


def test_download_source_raises_for_unknown_url(tmp_path):
    """Non-.git non-.zip URLs raise ValueError."""
    target = tmp_path / "unknown"
    with pytest.raises(ValueError, match="Cannot handle URL"):
        download_source("https://example.com/data.tar.gz", target)


def test_download_source_skips_without_subprocess_for_zip(tmp_path):
    """Existing directory is skipped even for zip URLs."""
    target = tmp_path / "brenton"
    target.mkdir()
    with patch("requests.get") as mock_get:
        download_source("https://ebible.org/Scriptures/eng-Brenton_usfx.zip", target)
        mock_get.assert_not_called()
