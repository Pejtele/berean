"""Query functions for the curated MT/LXX divergence index."""


def check_divergence(reference: str, conn) -> dict | None:
    """Check if a specific verse has a known divergence entry.

    Args:
        reference: Canonical format like "DEU.32.8"
        conn: SQLite connection

    Returns:
        Dict with all divergence fields, or None if no entry exists.
    """
    row = conn.execute(
        "SELECT * FROM divergences WHERE reference = ?", (reference,)
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def get_divergences(conn, category: str = None, has_dss: bool = False) -> list[dict]:
    """List divergences with optional filters.

    Args:
        conn: SQLite connection
        category: Filter by category (e.g., "christological", "divine_council")
        has_dss: If True, only return entries with DSS witness data
    """
    query = "SELECT * FROM divergences WHERE 1=1"
    params = []

    if category:
        query += " AND category = ?"
        params.append(category)

    if has_dss:
        query += " AND dss_witness IS NOT NULL AND dss_witness != ''"

    query += " ORDER BY reference"

    rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def divergence_stats(conn) -> dict:
    """Summary statistics about the divergence index."""
    total = conn.execute("SELECT COUNT(*) FROM divergences").fetchone()[0]

    by_category = {}
    for row in conn.execute(
        "SELECT category, COUNT(*) as cnt FROM divergences GROUP BY category"
    ):
        by_category[row["category"]] = row["cnt"]

    with_dss = conn.execute(
        "SELECT COUNT(*) FROM divergences WHERE dss_witness IS NOT NULL AND dss_witness != ''"
    ).fetchone()[0]

    nt_follows_lxx = conn.execute(
        "SELECT COUNT(*) FROM divergences WHERE nt_follows = 'LXX'"
    ).fetchone()[0]

    return {
        "total": total,
        "by_category": by_category,
        "with_dss": with_dss,
        "nt_follows_lxx": nt_follows_lxx,
    }
