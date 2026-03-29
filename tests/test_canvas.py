"""tests/test_canvas.py — Unit tests for berean.core.canvas (Investigation Canvas)."""

import pytest
from berean.core.canvas import (
    list_nodes, create_node, update_node, delete_node,
    list_connections, create_connection, delete_connection,
    list_workspaces, create_workspace, delete_workspace,
)


# ── Workspace tests ──────────────────────────────────────────────────────────

def test_default_workspace_exists(db):
    """The default 'Biblical Research' workspace should exist after create_tables."""
    workspaces = list_workspaces(db)
    assert len(workspaces) >= 1
    assert workspaces[0]["name"] == "Biblical Research"
    assert workspaces[0]["workspace_type"] == "biblical"


def test_create_workspace(db):
    ws_id = create_workspace(db, "Test Workspace", workspace_type="investigation", description="A test")
    assert ws_id >= 1
    workspaces = list_workspaces(db)
    names = [w["name"] for w in workspaces]
    assert "Test Workspace" in names


def test_delete_workspace(db):
    ws_id = create_workspace(db, "To Delete")
    assert delete_workspace(db, ws_id) is True
    workspaces = list_workspaces(db)
    ids = [w["id"] for w in workspaces]
    assert ws_id not in ids


def test_delete_workspace_not_found(db):
    assert delete_workspace(db, 99999) is False


# ── Node tests ───────────────────────────────────────────────────────────────

def test_create_node(db):
    node_id = create_node(db, 1, "note", {"title": "Test Note", "body": "Hello"})
    assert node_id >= 1
    nodes = list_nodes(db, 1)
    assert len(nodes) == 1
    assert nodes[0]["node_type"] == "note"
    assert nodes[0]["content"]["title"] == "Test Note"


def test_create_node_with_position(db):
    node_id = create_node(db, 1, "verse", {"title": "Gen 1:1", "body": "In the beginning..."},
                          x=200, y=350, reference_id="GEN.1.1")
    nodes = list_nodes(db, 1)
    node = [n for n in nodes if n["id"] == node_id][0]
    assert node["x"] == 200
    assert node["y"] == 350
    assert node["reference_id"] == "GEN.1.1"
    assert node["node_type"] == "verse"


def test_update_node_position(db):
    node_id = create_node(db, 1, "note", {"title": "Move me", "body": ""})
    assert update_node(db, node_id, x=500, y=600) is True
    nodes = list_nodes(db, 1)
    node = [n for n in nodes if n["id"] == node_id][0]
    assert node["x"] == 500
    assert node["y"] == 600


def test_update_node_content(db):
    node_id = create_node(db, 1, "note", {"title": "Original", "body": "Original body"})
    assert update_node(db, node_id, content={"title": "Updated", "body": "New body"}) is True
    nodes = list_nodes(db, 1)
    node = [n for n in nodes if n["id"] == node_id][0]
    assert node["content"]["title"] == "Updated"
    assert node["content"]["body"] == "New body"


def test_update_node_color(db):
    node_id = create_node(db, 1, "note", {"title": "Color", "body": ""})
    assert update_node(db, node_id, color="#ff0000") is True
    nodes = list_nodes(db, 1)
    node = [n for n in nodes if n["id"] == node_id][0]
    assert node["color"] == "#ff0000"


def test_update_node_no_fields(db):
    node_id = create_node(db, 1, "note", {"title": "No change", "body": ""})
    assert update_node(db, node_id) is False


def test_update_node_not_found(db):
    assert update_node(db, 99999, x=100) is False


def test_delete_node(db):
    node_id = create_node(db, 1, "note", {"title": "Delete me", "body": ""})
    assert delete_node(db, node_id) is True
    nodes = list_nodes(db, 1)
    assert len(nodes) == 0


def test_delete_node_not_found(db):
    assert delete_node(db, 99999) is False


# ── Connection tests ─────────────────────────────────────────────────────────

def test_create_connection(db):
    n1 = create_node(db, 1, "note", {"title": "A", "body": ""})
    n2 = create_node(db, 1, "note", {"title": "B", "body": ""})
    conn_id = create_connection(db, 1, n1, n2, label="causes")
    assert conn_id >= 1
    connections = list_connections(db, 1)
    assert len(connections) == 1
    assert connections[0]["from_node_id"] == n1
    assert connections[0]["to_node_id"] == n2
    assert connections[0]["label"] == "causes"


def test_create_connection_no_label(db):
    n1 = create_node(db, 1, "note", {"title": "A", "body": ""})
    n2 = create_node(db, 1, "note", {"title": "B", "body": ""})
    conn_id = create_connection(db, 1, n1, n2)
    connections = list_connections(db, 1)
    assert connections[0]["label"] is None
    assert connections[0]["color"] == "#cc0000"


def test_delete_connection(db):
    n1 = create_node(db, 1, "note", {"title": "A", "body": ""})
    n2 = create_node(db, 1, "note", {"title": "B", "body": ""})
    conn_id = create_connection(db, 1, n1, n2)
    assert delete_connection(db, conn_id) is True
    connections = list_connections(db, 1)
    assert len(connections) == 0


def test_delete_connection_not_found(db):
    assert delete_connection(db, 99999) is False


# ── Cascade tests ────────────────────────────────────────────────────────────

def test_delete_node_removes_connections(db):
    """Deleting a node should also delete any connections it participates in."""
    n1 = create_node(db, 1, "note", {"title": "A", "body": ""})
    n2 = create_node(db, 1, "note", {"title": "B", "body": ""})
    n3 = create_node(db, 1, "note", {"title": "C", "body": ""})
    create_connection(db, 1, n1, n2, label="x")
    create_connection(db, 1, n2, n3, label="y")
    create_connection(db, 1, n1, n3, label="z")

    # Delete node B — connections x (n1->n2) and y (n2->n3) should be removed
    delete_node(db, n2)
    connections = list_connections(db, 1)
    assert len(connections) == 1
    assert connections[0]["label"] == "z"


def test_delete_workspace_removes_nodes_and_connections(db):
    """Deleting a workspace should remove all its nodes and connections."""
    ws_id = create_workspace(db, "Disposable")
    n1 = create_node(db, ws_id, "note", {"title": "A", "body": ""})
    n2 = create_node(db, ws_id, "note", {"title": "B", "body": ""})
    create_connection(db, ws_id, n1, n2, label="link")

    # Verify they exist
    assert len(list_nodes(db, ws_id)) == 2
    assert len(list_connections(db, ws_id)) == 1

    # Delete workspace
    delete_workspace(db, ws_id)

    # Everything should be gone
    assert len(list_nodes(db, ws_id)) == 0
    assert len(list_connections(db, ws_id)) == 0


# ── Multi-workspace isolation ────────────────────────────────────────────────

def test_workspaces_isolated(db):
    """Nodes in one workspace should not appear when querying another."""
    ws1 = create_workspace(db, "WS1")
    ws2 = create_workspace(db, "WS2")
    create_node(db, ws1, "note", {"title": "In WS1", "body": ""})
    create_node(db, ws2, "note", {"title": "In WS2", "body": ""})

    nodes_ws1 = list_nodes(db, ws1)
    nodes_ws2 = list_nodes(db, ws2)
    assert len(nodes_ws1) == 1
    assert nodes_ws1[0]["content"]["title"] == "In WS1"
    assert len(nodes_ws2) == 1
    assert nodes_ws2[0]["content"]["title"] == "In WS2"


# ── Node type variety ────────────────────────────────────────────────────────

def test_all_node_types(db):
    """All six node types should be creatable and retrievable."""
    types = ["verse", "document", "note", "divergence", "atc", "entity"]
    for nt in types:
        create_node(db, 1, nt, {"title": f"Type {nt}", "body": f"Body for {nt}"})

    nodes = list_nodes(db, 1)
    assert len(nodes) == len(types)
    created_types = {n["node_type"] for n in nodes}
    assert created_types == set(types)
