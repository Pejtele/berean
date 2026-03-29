"""FastAPI server for Berean — serves JSON API and static web UI."""

import tempfile
from fastapi import FastAPI, Query, Depends, HTTPException, UploadFile, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path
from pydantic import BaseModel

from berean.config import DEFAULT_LANG, STATIC_DIR
from berean.db import get_db
from berean.core.parallel import parallel_lookup
from berean.core.divergence import check_divergence, get_divergences, divergence_stats
from berean.core.wordstudy import word_study, reverse_map, concept_study, list_concepts
from berean.core.atc import query_atc, atc_on_verse, atc_stats
from berean.core.chapter import get_chapter
from berean.core.documents import (
    upload_document, search_documents, list_documents,
    get_document, delete_document, document_stats,
)
from berean.investigate.claims import (
    add_claim, add_coverage, auto_coverage, examine,
    claim_status, claim_coverage_report, undertested_claims, list_claims,
)


app = FastAPI(title="Berean API", description="Bible Evidence & Research Analysis Network")


# ── Request body models ──────────────────────────────────────────────────────

class ClaimCreate(BaseModel):
    claim: str
    category: str | None = None
    origin: str | None = None

class CoverageCreate(BaseModel):
    reference: str
    relevance: str = "directly_relevant"

class AutoCoverageCreate(BaseModel):
    terms: list[str]

class ExaminationCreate(BaseModel):
    reference: str
    direction: str
    analysis: str
    strength: str = "moderate"
    evidence_type: str = "scripture"

class DocSearchRequest(BaseModel):
    query: str
    limit: int = 5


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


# ── Word Study endpoints ─────────────────────────────────────────────────────

@app.get("/api/word/{strongs}")
def word_study_endpoint(
    strongs: str,
    lang: str = Query(default=None),
    limit: int = Query(default=50),
    offset: int = Query(default=0),
    conn=Depends(get_db_conn),
):
    """Return all occurrences of a Strong's number with verse text."""
    return word_study(strongs, conn, lang=lang or DEFAULT_LANG, limit=limit, offset=offset)


@app.get("/api/reverse-map/{strongs}")
def reverse_map_endpoint(strongs: str, conn=Depends(get_db_conn)):
    """Show how a Hebrew Strong's number was translated into Greek across the LXX."""
    return reverse_map(strongs, conn)


@app.get("/api/concepts")
def concepts_list_endpoint():
    """List all named concepts from concepts.json."""
    return list_concepts()


@app.get("/api/concept/{concept_name}")
def concept_study_endpoint(
    concept_name: str,
    lang: str = Query(default=None),
    conn=Depends(get_db_conn),
):
    """Aggregate word-study results for all Strong's numbers in a concept."""
    try:
        return concept_study(concept_name, conn, lang=lang or DEFAULT_LANG)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ── Claims Testing Framework endpoints ───────────────────────────────────────
# IMPORTANT: /api/claims/undertested must be defined BEFORE /api/claims/{claim_id}
# so FastAPI doesn't treat "undertested" as an ID parameter.

@app.get("/api/claims")
def claims_list_endpoint(
    status: str = Query(default=None),
    conn=Depends(get_db_conn),
):
    """List all claims, optionally filtered by status."""
    return list_claims(conn, status=status)


@app.get("/api/claims/undertested")
def claims_undertested_endpoint(conn=Depends(get_db_conn)):
    """Return all claims where <50% of coverage entries have a verdict."""
    return undertested_claims(conn)


@app.get("/api/claims/{claim_id}")
def claim_status_endpoint(claim_id: int, conn=Depends(get_db_conn)):
    """Full claim status with coverage and examination summary."""
    result = claim_status(conn, claim_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found")
    return result


@app.get("/api/claims/{claim_id}/coverage")
def claim_coverage_endpoint(claim_id: int, conn=Depends(get_db_conn)):
    """Coverage report for a claim."""
    result = claim_coverage_report(conn, claim_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found")
    return result


@app.post("/api/claims")
def claims_create_endpoint(body: ClaimCreate, conn=Depends(get_db_conn)):
    """Create a new claim."""
    claim_id = add_claim(conn, body.claim, category=body.category, origin=body.origin)
    return {"id": claim_id, "claim": body.claim}


@app.post("/api/claims/{claim_id}/coverage")
def claims_add_coverage_endpoint(
    claim_id: int, body: CoverageCreate, conn=Depends(get_db_conn)
):
    """Add a coverage entry (a relevant passage) to a claim."""
    # Verify claim exists
    row = conn.execute("SELECT id FROM claims WHERE id = ?", (claim_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found")
    coverage_id = add_coverage(conn, claim_id, body.reference, relevance=body.relevance)
    return {"id": coverage_id, "claim_id": claim_id, "reference": body.reference}


@app.post("/api/claims/{claim_id}/auto-coverage")
def claims_auto_coverage_endpoint(
    claim_id: int, body: AutoCoverageCreate, conn=Depends(get_db_conn)
):
    """Auto-populate coverage by searching word glosses for given terms."""
    row = conn.execute("SELECT id FROM claims WHERE id = ?", (claim_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found")
    return auto_coverage(conn, claim_id, body.terms)


@app.post("/api/claims/{claim_id}/examine")
def claims_examine_endpoint(
    claim_id: int, body: ExaminationCreate, conn=Depends(get_db_conn)
):
    """Record an examination of a passage for a claim."""
    row = conn.execute("SELECT id FROM claims WHERE id = ?", (claim_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found")
    exam_id = examine(
        conn, claim_id, body.reference, body.direction, body.analysis,
        strength=body.strength, evidence_type=body.evidence_type,
    )
    return {"id": exam_id, "claim_id": claim_id, "reference": body.reference}


# ── ATC RAG endpoints ────────────────────────────────────────────────────────

@app.get("/api/atc")
def atc_query_endpoint(q: str = Query(...), limit: int = Query(default=5)):
    """Search the ATC corpus for Darwin's position on a topic."""
    return query_atc(q, limit=limit)


@app.get("/api/atc/stats")
def atc_stats_endpoint():
    """Return page and chunk counts from the ATC corpus."""
    return atc_stats()


@app.get("/api/atc/verse/{reference}")
def atc_verse_endpoint(reference: str, limit: int = Query(default=5)):
    """Check if Darwin addressed a specific verse."""
    return atc_on_verse(reference, limit=limit)


# ── Document RAG endpoints ──────────────────────────────────────────────────

@app.post("/api/documents/upload")
async def upload_doc(file: UploadFile, title: str = Form(None), conn=Depends(get_db_conn)):
    """Upload a document. Accepts multipart form data."""
    # Determine doc type from filename
    suffix = Path(file.filename).suffix.lstrip(".").lower() if file.filename else "txt"
    if suffix not in ("pdf", "docx", "txt", "md", "html", "htm"):
        raise HTTPException(status_code=400, detail=f"Unsupported file type: .{suffix}")

    # Save to temp file
    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{suffix}") as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = Path(tmp.name)

    try:
        doc_id = upload_document(
            conn, tmp_path,
            title=title or Path(file.filename).stem if file.filename else "Untitled",
            doc_type=suffix,
            source="upload",
        )
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        tmp_path.unlink(missing_ok=True)

    doc = get_document(conn, doc_id)
    return {"id": doc_id, "title": doc["title"], "chunks": doc["chunk_count"]}


@app.get("/api/documents/stats")
def doc_stats_endpoint(conn=Depends(get_db_conn)):
    """Document stats."""
    return document_stats(conn)


@app.get("/api/documents")
def list_docs(conn=Depends(get_db_conn)):
    """List all documents."""
    return list_documents(conn)


@app.get("/api/documents/{doc_id}")
def get_doc(doc_id: int, conn=Depends(get_db_conn)):
    """Get document detail."""
    doc = get_document(conn, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Document {doc_id} not found")
    return doc


@app.delete("/api/documents/{doc_id}")
def delete_doc(doc_id: int, conn=Depends(get_db_conn)):
    """Delete a document."""
    if not delete_document(conn, doc_id):
        raise HTTPException(status_code=404, detail=f"Document {doc_id} not found")
    return {"deleted": True, "id": doc_id}


@app.post("/api/documents/search")
def search_docs(body: DocSearchRequest, conn=Depends(get_db_conn)):
    """Semantic search across documents."""
    return search_documents(body.query, conn, limit=body.limit)


# ── Chapter Reader endpoint ───────────────────────────────────────────────

@app.get("/api/books")
def books_list(lang: str = Query(default=None), conn=Depends(get_db_conn)):
    """List all OT books with names and chapter counts for the Bible Navigator."""
    rows = conn.execute(
        "SELECT book_id, name_en, name_pl, abbrev_en, abbrev_pl, total_chapters "
        "FROM book_names ORDER BY mt_order"
    ).fetchall()
    effective_lang = lang or DEFAULT_LANG
    return [
        {
            "book_id": r["book_id"],
            "name": r["name_pl"] if effective_lang == "pl" and r["name_pl"] else r["name_en"],
            "abbrev": r["abbrev_pl"] if effective_lang == "pl" and r["abbrev_pl"] else r["abbrev_en"],
            "total_chapters": r["total_chapters"],
        }
        for r in rows
    ]


@app.get("/api/chapter/{book}/{chapter}")
def chapter_endpoint(
    book: str, chapter: int,
    lang: str = Query(default=None),
    conn=Depends(get_db_conn),
):
    """Return all data for a chapter: MT verses + words, LXX verses + words,
    translations, and divergence flags."""
    try:
        return get_chapter(book, chapter, conn, lang=lang or DEFAULT_LANG)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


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
