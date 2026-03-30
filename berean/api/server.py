"""FastAPI server for Berean — serves JSON API and static web UI."""

import json
import tempfile
from fastapi import FastAPI, Query, Depends, HTTPException, UploadFile, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from pathlib import Path
from pydantic import BaseModel

from berean.config import DEFAULT_LANG, STATIC_DIR
from berean.db import get_db, get_connection
from berean.config import DB_PATH
from berean.core.parallel import parallel_lookup
from berean.core.divergence import check_divergence, get_divergences, divergence_stats
from berean.core.wordstudy import word_study, reverse_map, concept_study, list_concepts, search_by_text
from berean.core.atc import query_atc, atc_on_verse, atc_stats
from berean.core.chapter import get_chapter
from berean.core.documents import (
    upload_document, search_documents, list_documents,
    get_document, delete_document, document_stats,
)
from berean.core.chat import (
    chat as chat_fn, chat_stream as chat_stream_fn,
    check_llm_available, parse_citations, build_context, format_system_prompt,
)
from berean.investigate.claims import (
    add_claim, add_coverage, auto_coverage, examine,
    claim_status, claim_coverage_report, undertested_claims, list_claims,
)
from berean.core.canvas import (
    list_nodes, create_node, update_node, delete_node,
    list_connections, create_connection, delete_connection,
    list_workspaces, create_workspace, delete_workspace,
)


app = FastAPI(title="Berean API", description="Bible Evidence & Research Analysis Network")


@app.on_event("startup")
def startup_init_db():
    """Run schema migrations + CREATE TABLE IF NOT EXISTS exactly once at startup."""
    conn = get_db()  # handles migrations + create_tables
    conn.close()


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

class ChatRequest(BaseModel):
    message: str
    workspace_id: int = 1
    conversation_id: int | None = None  # None = start new conversation

class WorkspaceCreate(BaseModel):
    name: str
    workspace_type: str = "general"
    description: str | None = None

class NodeCreate(BaseModel):
    node_type: str
    content: dict
    x: float = 100
    y: float = 100
    reference_id: str | None = None
    color: str = "#ffffff"

class NodeUpdate(BaseModel):
    x: float | None = None
    y: float | None = None
    width: float | None = None
    height: float | None = None
    content: dict | None = None
    color: str | None = None

class ConnectionCreate(BaseModel):
    from_node_id: int
    to_node_id: int
    label: str | None = None
    color: str = "#cc0000"

class DiscoverRequest(BaseModel):
    action_type: str
    context: dict
    workspace_id: int = 1

class DismissRequest(BaseModel):
    source_type: str
    source_id: str
    workspace_id: int = 1


def get_db_conn():
    """Dependency: yields a plain connection per request (no DDL — schema is
    initialised once at startup to avoid per-request write contention)."""
    conn = get_connection(DB_PATH)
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


@app.get("/api/word-search")
def word_search_endpoint(
    q: str = Query(...),
    lang: str = Query(default=None),
    limit: int = Query(default=30),
    conn=Depends(get_db_conn),
):
    """Search for a word in glosses and original-language text."""
    return search_by_text(q, conn, lang=lang or DEFAULT_LANG, limit=limit)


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


# ── Chat endpoints ────────────────────────────────────────────────────────

MAX_USER_TURNS = 5  # Hard limit: 5 user questions per conversation


def _get_or_create_conversation(conn, workspace_id: int, conversation_id: int | None, first_message: str) -> int:
    """Get existing conversation or create a new one. Returns conversation_id."""
    if conversation_id:
        row = conn.execute(
            "SELECT id, user_turns FROM conversations WHERE id = ? AND workspace_id = ?",
            (conversation_id, workspace_id),
        ).fetchone()
        if row:
            if row["user_turns"] >= MAX_USER_TURNS:
                raise HTTPException(
                    status_code=429,
                    detail=f"Conversation limit reached ({MAX_USER_TURNS} questions). "
                           "Start a new conversation to continue researching."
                )
            return row["id"]

    # Create new conversation, title from first ~60 chars of first message
    title = first_message[:60].strip()
    if len(first_message) > 60:
        title += "..."
    cursor = conn.execute(
        "INSERT INTO conversations (workspace_id, title, user_turns) VALUES (?, ?, 0)",
        (workspace_id, title),
    )
    conn.commit()
    return cursor.lastrowid


def _load_conversation_history(conn, conversation_id: int) -> list[dict]:
    """Load all messages in a conversation for the LLM context."""
    rows = conn.execute(
        """SELECT role, content FROM chat_messages
           WHERE conversation_id = ?
           ORDER BY created_at ASC""",
        (conversation_id,),
    ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in rows]


def _save_chat_message(conn, conversation_id: int, workspace_id: int,
                       role: str, content: str, citations: list | None = None):
    """Persist a chat message and bump conversation turn count if user."""
    conn.execute(
        """INSERT INTO chat_messages (conversation_id, workspace_id, role, content, citations)
           VALUES (?, ?, ?, ?, ?)""",
        (conversation_id, workspace_id, role, content,
         json.dumps(citations) if citations else None),
    )
    if role == "user":
        conn.execute(
            """UPDATE conversations SET user_turns = user_turns + 1,
               updated_at = CURRENT_TIMESTAMP WHERE id = ?""",
            (conversation_id,),
        )
    conn.commit()


@app.get("/api/chat/status")
def chat_status():
    """Check if the LLM backend is reachable."""
    return check_llm_available()


@app.post("/api/chat")
def chat_endpoint(body: ChatRequest, conn=Depends(get_db_conn)):
    """Non-streaming chat with conversation tracking and 5-turn limit."""
    # Get or create conversation (raises 429 if limit reached)
    conv_id = _get_or_create_conversation(conn, body.workspace_id, body.conversation_id, body.message)

    # Load conversation history (only this conversation, not all workspace messages)
    history = _load_conversation_history(conn, conv_id)

    # Save user message
    _save_chat_message(conn, conv_id, body.workspace_id, "user", body.message)

    # Call LLM
    result = chat_fn(body.message, history, conn)

    if result["error"]:
        return {
            "response": None,
            "conversation_id": conv_id,
            "error": result["error"],
            "context_summary": {
                "references_found": result["context"].get("references_found", []),
                "atc_count": len(result["context"].get("atc_results", [])),
                "doc_count": len(result["context"].get("doc_results", [])),
            },
        }

    response_text = result["response"]
    citations = parse_citations(response_text) if response_text else []

    # Save assistant message
    _save_chat_message(conn, conv_id, body.workspace_id, "assistant", response_text, citations)

    # Get updated turn count
    turns = conn.execute("SELECT user_turns FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    remaining = MAX_USER_TURNS - (turns["user_turns"] if turns else 0)

    return {
        "response": response_text,
        "conversation_id": conv_id,
        "citations": citations,
        "turns_remaining": remaining,
        "context_summary": {
            "references_found": result["context"].get("references_found", []),
            "atc_count": len(result["context"].get("atc_results", [])),
            "doc_count": len(result["context"].get("doc_results", [])),
        },
    }


@app.get("/api/chat/stream")
async def chat_stream_endpoint(
    message: str = Query(...),
    workspace_id: int = Query(default=1),
    conversation_id: int = Query(default=None),
    conn=Depends(get_db_conn),
):
    """Streaming chat with conversation tracking and 5-turn limit."""
    # Get or create conversation (raises 429 if limit reached)
    conv_id = _get_or_create_conversation(conn, workspace_id, conversation_id, message)

    # Load conversation history (only this conversation)
    history = _load_conversation_history(conn, conv_id)

    # Save user message
    _save_chat_message(conn, conv_id, workspace_id, "user", message)

    # Get remaining turns to send in first SSE event
    turns = conn.execute("SELECT user_turns FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    remaining = MAX_USER_TURNS - (turns["user_turns"] if turns else 0)

    def event_generator():
        # First event: metadata (conversation_id, turns_remaining)
        yield f"data: {{\"meta\": {{\"conversation_id\": {conv_id}, \"turns_remaining\": {remaining}}}}}\n\n"

        full_response = []
        try:
            for chunk in chat_stream_fn(message, history, conn):
                full_response.append(chunk)
                yield f"data: {chunk}\n\n"
            yield "data: [DONE]\n\n"

            # Save the complete assistant response
            complete_text = "".join(full_response)
            if complete_text and not complete_text.startswith("ERROR:"):
                citations = parse_citations(complete_text)
                _save_chat_message(conn, conv_id, workspace_id, "assistant", complete_text, citations)
        except Exception as e:
            yield f"data: ERROR: {e}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── Conversation management ──────────────────────────────────────────────

@app.get("/api/conversations")
def list_conversations(
    workspace_id: int = Query(default=1),
    limit: int = Query(default=20),
    conn=Depends(get_db_conn),
):
    """List conversations in a workspace, newest first."""
    rows = conn.execute(
        """SELECT id, workspace_id, title, user_turns, created_at, updated_at
           FROM conversations
           WHERE workspace_id = ?
           ORDER BY updated_at DESC LIMIT ?""",
        (workspace_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/conversations/{conversation_id}/messages")
def get_conversation_messages(
    conversation_id: int,
    conn=Depends(get_db_conn),
):
    """Return all messages in a conversation."""
    rows = conn.execute(
        """SELECT id, role, content, citations, created_at
           FROM chat_messages
           WHERE conversation_id = ?
           ORDER BY created_at ASC""",
        (conversation_id,),
    ).fetchall()

    messages = []
    for r in rows:
        msg = {
            "id": r["id"],
            "role": r["role"],
            "content": r["content"],
            "created_at": r["created_at"],
        }
        try:
            msg["citations"] = json.loads(r["citations"]) if r["citations"] else []
        except (json.JSONDecodeError, TypeError):
            msg["citations"] = []
        messages.append(msg)

    # Include conversation metadata
    conv = conn.execute(
        "SELECT user_turns FROM conversations WHERE id = ?", (conversation_id,)
    ).fetchone()
    turns_remaining = MAX_USER_TURNS - (conv["user_turns"] if conv else 0)

    return {"messages": messages, "turns_remaining": turns_remaining, "conversation_id": conversation_id}


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, conn=Depends(get_db_conn)):
    """Delete a conversation and its messages."""
    conn.execute("DELETE FROM chat_messages WHERE conversation_id = ?", (conversation_id,))
    conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
    conn.commit()
    return {"deleted": True, "conversation_id": conversation_id}


@app.get("/api/chat/history")
def chat_history(
    workspace_id: int = Query(default=1),
    limit: int = Query(default=50),
    conn=Depends(get_db_conn),
):
    """Return recent chat messages for a workspace (legacy, returns latest conversation)."""
    # Find the latest conversation
    conv = conn.execute(
        """SELECT id FROM conversations WHERE workspace_id = ?
           ORDER BY updated_at DESC LIMIT 1""",
        (workspace_id,),
    ).fetchone()
    if not conv:
        return []

    rows = conn.execute(
        """SELECT id, role, content, citations, created_at
           FROM chat_messages
           WHERE conversation_id = ?
           ORDER BY created_at ASC LIMIT ?""",
        (conv["id"], limit),
    ).fetchall()

    messages = []
    for r in rows:
        msg = {
            "id": r["id"],
            "role": r["role"],
            "content": r["content"],
            "created_at": r["created_at"],
        }
        try:
            msg["citations"] = json.loads(r["citations"]) if r["citations"] else []
        except (json.JSONDecodeError, TypeError):
            msg["citations"] = []
        messages.append(msg)
    return messages


@app.delete("/api/chat/history")
def clear_chat_history(
    workspace_id: int = Query(default=1),
    conn=Depends(get_db_conn),
):
    """Clear all conversations in a workspace."""
    conv_ids = [r["id"] for r in conn.execute(
        "SELECT id FROM conversations WHERE workspace_id = ?", (workspace_id,)
    ).fetchall()]
    if conv_ids:
        placeholders = ",".join("?" * len(conv_ids))
        conn.execute(f"DELETE FROM chat_messages WHERE conversation_id IN ({placeholders})", conv_ids)
        conn.execute(f"DELETE FROM conversations WHERE id IN ({placeholders})", conv_ids)
    conn.commit()
    return {"cleared": True, "workspace_id": workspace_id}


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


# ── Canvas / Workspace endpoints ─────────────────────────────────────────

@app.get("/api/workspaces")
def workspaces_list(conn=Depends(get_db_conn)):
    """List all workspaces."""
    return list_workspaces(conn)


@app.post("/api/workspaces")
def workspace_create(body: WorkspaceCreate, conn=Depends(get_db_conn)):
    """Create a new workspace."""
    ws_id = create_workspace(
        conn, body.name, workspace_type=body.workspace_type, description=body.description
    )
    return {"id": ws_id, "name": body.name}


@app.delete("/api/workspaces/{workspace_id}")
def workspace_delete(workspace_id: int, conn=Depends(get_db_conn)):
    """Delete a workspace and all its nodes/connections."""
    if not delete_workspace(conn, workspace_id):
        raise HTTPException(status_code=404, detail=f"Workspace {workspace_id} not found")
    return {"deleted": True, "id": workspace_id}


@app.get("/api/canvas/{workspace_id}/nodes")
def canvas_get(workspace_id: int, conn=Depends(get_db_conn)):
    """Return all nodes and connections for a workspace."""
    return {
        "nodes": list_nodes(conn, workspace_id),
        "connections": list_connections(conn, workspace_id),
    }


@app.post("/api/canvas/{workspace_id}/nodes")
def canvas_create_node(workspace_id: int, body: NodeCreate, conn=Depends(get_db_conn)):
    """Create a canvas node."""
    node_id = create_node(
        conn, workspace_id, body.node_type, body.content,
        x=body.x, y=body.y, reference_id=body.reference_id, color=body.color,
    )
    return {"id": node_id, "workspace_id": workspace_id}


@app.put("/api/canvas/{workspace_id}/nodes/{node_id}")
def canvas_update_node(workspace_id: int, node_id: int, body: NodeUpdate, conn=Depends(get_db_conn)):
    """Update a canvas node (position, size, content, color)."""
    kwargs = body.model_dump(exclude_none=True)
    if not update_node(conn, node_id, **kwargs):
        raise HTTPException(status_code=404, detail=f"Node {node_id} not found")
    return {"updated": True, "id": node_id}


@app.delete("/api/canvas/{workspace_id}/nodes/{node_id}")
def canvas_delete_node(workspace_id: int, node_id: int, conn=Depends(get_db_conn)):
    """Delete a canvas node and its connections."""
    if not delete_node(conn, node_id):
        raise HTTPException(status_code=404, detail=f"Node {node_id} not found")
    return {"deleted": True, "id": node_id}


@app.post("/api/canvas/{workspace_id}/connections")
def canvas_create_connection(workspace_id: int, body: ConnectionCreate, conn=Depends(get_db_conn)):
    """Create a connection between two nodes."""
    conn_id = create_connection(
        conn, workspace_id, body.from_node_id, body.to_node_id,
        label=body.label, color=body.color,
    )
    return {"id": conn_id, "workspace_id": workspace_id}


@app.delete("/api/canvas/{workspace_id}/connections/{connection_id}")
def canvas_delete_connection(workspace_id: int, connection_id: int, conn=Depends(get_db_conn)):
    """Delete a connection."""
    if not delete_connection(conn, connection_id):
        raise HTTPException(status_code=404, detail=f"Connection {connection_id} not found")
    return {"deleted": True, "id": connection_id}


# ── Discovery (Serendipity Engine) endpoints ──────────────────────────────

@app.post("/api/discover")
def discover_endpoint(body: DiscoverRequest, conn=Depends(get_db_conn)):
    """Run cross-dataset discovery based on a user action."""
    from berean.core.discovery import discover
    results = discover(body.action_type, body.context, body.workspace_id, conn)
    return {"discoveries": results}


@app.post("/api/discover/dismiss")
def dismiss_discovery_endpoint(body: DismissRequest, conn=Depends(get_db_conn)):
    """Dismiss a discovery so it won't appear again."""
    from berean.core.discovery import dismiss_discovery
    dismiss_discovery(conn, body.workspace_id, body.source_type, body.source_id)
    return {"ok": True}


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
