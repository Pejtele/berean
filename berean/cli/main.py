"""Berean CLI — ingestion and server management commands."""

import click
from pathlib import Path


@click.group()
def cli():
    """Berean — Bible Evidence & Research Analysis Network"""
    pass


@cli.group()
def ingest():
    """Data ingestion commands."""
    pass


@ingest.command("all")
def ingest_all():
    """Run the full ingestion pipeline (download → parse → align → seed)."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR, SEEDS_DIR
    from berean.ingest.download import download_all
    from berean.ingest.book_names import load_book_names
    from berean.ingest.mt import ingest_mt
    from berean.ingest.lxx import ingest_lxx
    from berean.ingest.translations import ingest_translations
    from berean.ingest.verse_map import build_verse_map
    from berean.ingest.glosses import build_glosses
    from berean.ingest.divergences import load_divergences

    click.echo("=== Berean Ingestion Pipeline ===\n")

    click.echo("Step 1/8: Downloading sources...")
    download_all()

    conn = get_db()

    click.echo("Step 2/8: Loading book names...")
    load_book_names(conn, SEEDS_DIR / "book_names.json")

    click.echo("Step 3/8: Parsing MT (Masoretic Text)...")
    ingest_mt(conn, SOURCES_DIR)

    click.echo("Step 4/8: Parsing LXX (Septuagint)...")
    ingest_lxx(conn, SOURCES_DIR)

    click.echo("Step 5/8: Parsing translations (KJV, BG, Brenton)...")
    ingest_translations(conn, SOURCES_DIR)

    click.echo("Step 6/8: Building verse alignment (MT ↔ LXX)...")
    build_verse_map(conn, overrides_path=SEEDS_DIR / "verse_map_overrides.json")

    click.echo("Step 7/8: Applying glosses...")
    build_glosses(conn, sources_dir=SOURCES_DIR)

    click.echo("Step 8/8: Seeding divergence index...")
    load_divergences(conn, SEEDS_DIR / "divergences.json")

    conn.close()
    click.echo("\n✓ Ingestion complete!")


# Individual ingestion subcommands
@ingest.command("download")
def ingest_download():
    """Download source data repositories."""
    from berean.ingest.download import download_all
    download_all()
    click.echo("✓ Downloads complete!")


@ingest.command("seeds")
def ingest_seeds():
    """Load seed data (book names + divergences)."""
    from berean.db import get_db
    from berean.config import SEEDS_DIR
    from berean.ingest.book_names import load_book_names
    from berean.ingest.divergences import load_divergences
    conn = get_db()
    load_book_names(conn, SEEDS_DIR / "book_names.json")
    load_divergences(conn, SEEDS_DIR / "divergences.json")
    conn.close()
    click.echo("✓ Seeds loaded!")


@ingest.command("mt")
def ingest_mt_cmd():
    """Parse Masoretic Text from morphhb."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR
    from berean.ingest.mt import ingest_mt as _ingest_mt
    conn = get_db()
    _ingest_mt(conn, SOURCES_DIR)
    conn.close()
    click.echo("✓ MT ingestion complete!")


@ingest.command("lxx")
def ingest_lxx_cmd():
    """Parse Septuagint from Rahlfs-1935."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR
    from berean.ingest.lxx import ingest_lxx as _ingest_lxx
    conn = get_db()
    _ingest_lxx(conn, SOURCES_DIR)
    conn.close()
    click.echo("✓ LXX ingestion complete!")


@ingest.command("translations")
def ingest_translations_cmd():
    """Parse KJV, Biblia Gdańska, and Brenton."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR
    from berean.ingest.translations import ingest_translations as _ingest
    conn = get_db()
    _ingest(conn, SOURCES_DIR)
    conn.close()
    click.echo("✓ Translations ingestion complete!")


@ingest.command("verse-map")
def ingest_verse_map():
    """Build MT↔LXX verse alignment."""
    from berean.db import get_db
    from berean.config import SEEDS_DIR
    from berean.ingest.verse_map import build_verse_map
    conn = get_db()
    build_verse_map(conn, overrides_path=SEEDS_DIR / "verse_map_overrides.json")
    conn.close()
    click.echo("✓ Verse alignment complete!")


@ingest.command("glosses")
def ingest_glosses():
    """Apply Strong's Hebrew glosses."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR
    from berean.ingest.glosses import build_glosses
    conn = get_db()
    build_glosses(conn, sources_dir=SOURCES_DIR)
    conn.close()
    click.echo("✓ Glosses applied!")


@cli.command()
@click.option("--host", default=None, help="Server host (default: from config.toml)")
@click.option("--port", default=None, type=int, help="Server port (default: from config.toml)")
def serve(host, port):
    """Start the Berean web server."""
    import uvicorn
    from berean.config import SERVER_HOST, SERVER_PORT

    h = host or SERVER_HOST
    p = port or SERVER_PORT
    click.echo(f"Starting Berean at http://{h}:{p}")
    uvicorn.run("berean.api.server:app", host=h, port=p, reload=False)
