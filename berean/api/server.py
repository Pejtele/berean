"""FastAPI server for Berean — serves JSON API and static web UI."""

from fastapi import FastAPI, Query, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path

from berean.config import DEFAULT_LANG, STATIC_DIR
from berean.db import get_db
from berean.core.parallel import parallel_lookup
from berean.core.divergence import check_divergence, get_divergences, divergence_stats


app = FastAPI(title="Berean API", description="Bible Evidence & Research Analysis Network")


def get_db_conn():
    """Dependency: yields a database connection, closes after request."""
    conn = get_db()
    try:
        yield conn
    finally:
        conn.close()


@app.get("/api/lookup/{reference}")
def lookup(reference: str, lang: str = Query(default=None), conn=Depends(get_db_conn)):
    """Look up a verse with parallel MT/LXX data, translations, and divergences."""
    try:
        result = parallel_lookup(reference, conn, lang=lang or DEFAULT_LANG)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return result


@app.get("/api/divergences")
def divergences_list(
    category: str = Query(default=None),
    has_dss: bool = Query(default=False),
    conn=Depends(get_db_conn)
):
    """List all divergences with optional category/DSS filters."""
    return get_divergences(conn, category=category, has_dss=has_dss)


@app.get("/api/divergence/{reference}")
def divergence_single(reference: str, conn=Depends(get_db_conn)):
    """Get a single divergence entry by canonical reference."""
    result = check_divergence(reference, conn)
    if result is None:
        raise HTTPException(status_code=404, detail=f"No divergence entry for {reference}")
    return result


@app.get("/api/stats")
def stats(conn=Depends(get_db_conn)):
    """Divergence index summary statistics."""
    return divergence_stats(conn)


# Serve static files and index.html
# Mount static files only if the directory exists
if STATIC_DIR.exists():
    @app.get("/")
    def index():
        index_path = STATIC_DIR / "index.html"
        if index_path.exists():
            return FileResponse(str(index_path))
        raise HTTPException(status_code=404, detail="Web UI not built yet")

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
