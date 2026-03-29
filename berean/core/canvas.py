"""
berean/core/canvas.py — Canvas node and connection management.

Provides CRUD operations for workspaces, nodes, and connections on the
investigation canvas. Nodes are JSON-content cards positioned on an infinite
2D surface; connections are directed edges between them.
"""

import json
import sqlite3


# ── Workspaces ──────────────────────────────────────────────────────────────

def list_workspaces(conn: sqlite3.Connection) -> list[dict]:
    """List all workspaces."""
    rows = conn.execute(
        "SELECT id, name, workspace_type, description, created_at, updated_at "
        "FROM workspaces ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]


def create_workspace(
    conn: sqlite3.Connection,
    name: str,
    workspace_type: str = "general",
    description: str | None = None,
) -> int:
    """Create a workspace. Returns workspace ID."""
    cur = conn.execute(
        "INSERT INTO workspaces (name, workspace_type, description) VALUES (?, ?, ?)",
        (name, workspace_type, description),
    )
    conn.commit()
    return cur.lastrowid


def delete_workspace(conn: sqlite3.Connection, workspace_id: int) -> bool:
    """Delete a workspace and all its nodes/connections (via CASCADE)."""
    # SQLite needs PRAGMA foreign_keys=ON for CASCADE to work.
    # Since we can't guarantee that, delete children explicitly.
    conn.execute("DELETE FROM canvas_connections WHERE workspace_id = ?", (workspace_id,))
    conn.execute("DELETE FROM canvas_nodes WHERE workspace_id = ?", (workspace_id,))
    cur = conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))
    conn.commit()
    return cur.rowcount > 0


# ── Canvas Nodes ────────────────────────────────────────────────────────────

def list_nodes(conn: sqlite3.Connection, workspace_id: int = 1) -> list[dict]:
    """Return all nodes for a workspace with parsed content JSON."""
    rows = conn.execute(
        "SELECT id, workspace_id, node_type, reference_id, x, y, width, height, "
        "content, color, created_at FROM canvas_nodes WHERE workspace_id = ? "
        "ORDER BY created_at",
        (workspace_id,),
    ).fetchall()
    results = []
    for r in rows:
        node = dict(r)
        # Parse content JSON so the API returns it as an object
        try:
            node["content"] = json.loads(node["content"])
        except (json.JSONDecodeError, TypeError):
            node["content"] = {"title": "", "body": node["content"] or ""}
        results.append(node)
    return results


def create_node(
    conn: sqlite3.Connection,
    workspace_id: int,
    node_type: str,
    content: dict,
    x: float = 100,
    y: float = 100,
    reference_id: str | None = None,
    color: str = "#ffffff",
) -> int:
    """Create a node. Returns node ID."""
    content_json = json.dumps(content, ensure_ascii=False)
    cur = conn.execute(
        "INSERT INTO canvas_nodes (workspace_id, node_type, reference_id, x, y, content, color) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (workspace_id, node_type, reference_id, x, y, content_json, color),
    )
    conn.commit()
    return cur.lastrowid


def update_node(conn: sqlite3.Connection, node_id: int, **kwargs) -> bool:
    """Update node position, size, content, or color. Only updates provided fields."""
    allowed = {"x", "y", "width", "height", "content", "color"}
    updates = {}
    for key, val in kwargs.items():
        if key in allowed and val is not None:
            if key == "content" and isinstance(val, dict):
                updates[key] = json.dumps(val, ensure_ascii=False)
            else:
                updates[key] = val

    if not updates:
        return False

    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [node_id]
    cur = conn.execute(
        f"UPDATE canvas_nodes SET {set_clause} WHERE id = ?",
        values,
    )
    conn.commit()
    return cur.rowcount > 0


def delete_node(conn: sqlite3.Connection, node_id: int) -> bool:
    """Delete a node and its connections."""
    conn.execute(
        "DELETE FROM canvas_connections WHERE from_node_id = ? OR to_node_id = ?",
        (node_id, node_id),
    )
    cur = conn.execute("DELETE FROM canvas_nodes WHERE id = ?", (node_id,))
    conn.commit()
    return cur.rowcount > 0


# ── Canvas Connections ──────────────────────────────────────────────────────

def list_connections(conn: sqlite3.Connection, workspace_id: int = 1) -> list[dict]:
    """Return all connections for a workspace."""
    rows = conn.execute(
        "SELECT id, workspace_id, from_node_id, to_node_id, label, color "
        "FROM canvas_connections WHERE workspace_id = ? ORDER BY id",
        (workspace_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def create_connection(
    conn: sqlite3.Connection,
    workspace_id: int,
    from_id: int,
    to_id: int,
    label: str | None = None,
    color: str = "#cc0000",
) -> int:
    """Create a connection between two nodes. Returns connection ID."""
    cur = conn.execute(
        "INSERT INTO canvas_connections (workspace_id, from_node_id, to_node_id, label, color) "
        "VALUES (?, ?, ?, ?, ?)",
        (workspace_id, from_id, to_id, label, color),
    )
    conn.commit()
    return cur.lastrowid


def delete_connection(conn: sqlite3.Connection, conn_id: int) -> bool:
    """Delete a connection."""
    cur = conn.execute("DELETE FROM canvas_connections WHERE id = ?", (conn_id,))
    conn.commit()
    return cur.rowcount > 0
