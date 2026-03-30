"""berean/investigate/claims.py — Claims testing framework.

The "self-research honesty module": tracks research claims, which passages
are relevant to each claim, and whether those passages have actually been
examined.  Flags claims where a verdict was declared but fewer than half the
relevant passages were examined ("undertested").

Database tables used: claims, claim_coverage, claim_examination
(all created by berean.db.create_tables).
"""

import sqlite3


# ── CRUD operations ──────────────────────────────────────────────────────────


def add_claim(
    conn: sqlite3.Connection,
    claim: str,
    category: str | None = None,
    origin: str | None = None,
) -> int:
    """Insert a new claim and return its id."""
    cur = conn.execute(
        "INSERT INTO claims (claim, category, origin) VALUES (?, ?, ?)",
        (claim, category, origin),
    )
    conn.commit()
    return cur.lastrowid


def add_coverage(
    conn: sqlite3.Connection,
    claim_id: int,
    reference: str,
    relevance: str = "directly_relevant",
) -> int:
    """Add a coverage entry (a passage relevant to a claim). Returns its id."""
    cur = conn.execute(
        "INSERT INTO claim_coverage (claim_id, reference, relevance) VALUES (?, ?, ?)",
        (claim_id, reference, relevance),
    )
    conn.commit()
    return cur.lastrowid


def auto_coverage(
    conn: sqlite3.Connection,
    claim_id: int,
    terms: list[str],
) -> dict:
    """Auto-populate coverage by searching gloss_en in words_mt and words_lxx.

    For each term, finds distinct (book, chapter, verse) where gloss_en contains
    the term (case-insensitive), then inserts them as coverage entries if they
    don't already exist for the claim.

    Returns dict with keys: added (int), skipped (int), references (list of str).
    """
    added = 0
    skipped = 0
    references = []

    existing = {
        row["reference"]
        for row in conn.execute(
            "SELECT reference FROM claim_coverage WHERE claim_id = ?",
            (claim_id,),
        ).fetchall()
    }

    found_refs: set[str] = set()
    for term in terms:
        pattern = f"%{term}%"
        # Search MT words
        for row in conn.execute(
            """SELECT DISTINCT book, chapter, verse FROM words_mt
               WHERE gloss_en LIKE ?""",
            (pattern,),
        ).fetchall():
            found_refs.add(f"{row['book']}.{row['chapter']}.{row['verse']}")

        # Search LXX words
        for row in conn.execute(
            """SELECT DISTINCT book, chapter, verse FROM words_lxx
               WHERE gloss_en LIKE ?""",
            (pattern,),
        ).fetchall():
            found_refs.add(f"{row['book']}.{row['chapter']}.{row['verse']}")

    for ref in sorted(found_refs):
        if ref in existing:
            skipped += 1
        else:
            conn.execute(
                "INSERT INTO claim_coverage (claim_id, reference, relevance) VALUES (?, ?, ?)",
                (claim_id, ref, "auto_discovered"),
            )
            added += 1
            references.append(ref)

    conn.commit()
    return {"added": added, "skipped": skipped, "references": references}


def examine(
    conn: sqlite3.Connection,
    claim_id: int,
    reference: str,
    direction: str,
    analysis: str,
    strength: str = "moderate",
    evidence_type: str = "scripture",
) -> int:
    """Record an examination of a passage for a claim. Returns examination id.

    Also marks the corresponding coverage entry as examined and stores
    the direction as the result.
    """
    cur = conn.execute(
        """INSERT INTO claim_examination
           (claim_id, reference, direction, analysis, strength, evidence_type)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (claim_id, reference, direction, analysis, strength, evidence_type),
    )

    # Mark coverage entry as examined
    conn.execute(
        """UPDATE claim_coverage SET examined = 1, result = ?
           WHERE claim_id = ? AND reference = ?""",
        (direction, claim_id, reference),
    )

    conn.commit()
    return cur.lastrowid


# ── Query operations ─────────────────────────────────────────────────────────


def claim_status(conn: sqlite3.Connection, claim_id: int) -> dict | None:
    """Return full claim status including coverage and examination summary.

    Returns None if claim_id does not exist.
    """
    row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
    if row is None:
        return None

    coverage = conn.execute(
        "SELECT * FROM claim_coverage WHERE claim_id = ?", (claim_id,)
    ).fetchall()

    examinations = conn.execute(
        "SELECT * FROM claim_examination WHERE claim_id = ?", (claim_id,)
    ).fetchall()

    total_coverage = len(coverage)
    examined_count = sum(1 for c in coverage if c["examined"])
    with_verdict = sum(1 for c in coverage if c["result"] is not None)

    return {
        "id": row["id"],
        "claim": row["claim"],
        "category": row["category"],
        "origin": row["origin"],
        "status": row["status"],
        "methodology": row["methodology"],
        "created_at": row["created_at"],
        "coverage_total": total_coverage,
        "coverage_examined": examined_count,
        "coverage_with_verdict": with_verdict,
        "coverage_pct": round(examined_count / total_coverage * 100, 1)
        if total_coverage > 0
        else 0.0,
        "examinations": [
            {
                "id": e["id"],
                "reference": e["reference"],
                "direction": e["direction"],
                "analysis": e["analysis"],
                "strength": e["strength"],
                "evidence_type": e["evidence_type"],
                "created_at": e["created_at"],
            }
            for e in examinations
        ],
    }


def claim_coverage_report(conn: sqlite3.Connection, claim_id: int) -> dict | None:
    """Return detailed coverage breakdown for a claim.

    Returns None if claim_id does not exist.
    """
    row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
    if row is None:
        return None

    coverage = conn.execute(
        "SELECT * FROM claim_coverage WHERE claim_id = ? ORDER BY reference",
        (claim_id,),
    ).fetchall()

    total = len(coverage)
    examined = sum(1 for c in coverage if c["examined"])

    entries = [
        {
            "id": c["id"],
            "reference": c["reference"],
            "relevance": c["relevance"],
            "examined": bool(c["examined"]),
            "result": c["result"],
            "notes": c["notes"],
        }
        for c in coverage
    ]

    return {
        "claim_id": claim_id,
        "claim": row["claim"],
        "total_passages": total,
        "examined_passages": examined,
        "coverage_pct": round(examined / total * 100, 1) if total > 0 else 0.0,
        "entries": entries,
    }


def undertested_claims(conn: sqlite3.Connection) -> list[dict]:
    """Return all claims where <50% of coverage entries have a verdict.

    A claim is 'undertested' if it has coverage entries but fewer than half
    have been examined with a result/verdict recorded.
    """
    claims = conn.execute("SELECT * FROM claims").fetchall()
    result = []

    for c in claims:
        coverage = conn.execute(
            "SELECT examined, result FROM claim_coverage WHERE claim_id = ?",
            (c["id"],),
        ).fetchall()

        total = len(coverage)
        if total == 0:
            # No coverage at all counts as undertested
            result.append({
                "id": c["id"],
                "claim": c["claim"],
                "category": c["category"],
                "status": c["status"],
                "coverage_total": 0,
                "coverage_with_verdict": 0,
                "coverage_pct": 0.0,
            })
            continue

        with_verdict = sum(1 for cv in coverage if cv["result"] is not None)
        pct = round(with_verdict / total * 100, 1)

        if pct < 50.0:
            result.append({
                "id": c["id"],
                "claim": c["claim"],
                "category": c["category"],
                "status": c["status"],
                "coverage_total": total,
                "coverage_with_verdict": with_verdict,
                "coverage_pct": pct,
            })

    return result


def list_claims(conn: sqlite3.Connection, status: str | None = None) -> list[dict]:
    """List all claims, optionally filtered by status."""
    if status:
        rows = conn.execute(
            "SELECT * FROM claims WHERE status = ? ORDER BY created_at DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM claims ORDER BY created_at DESC"
        ).fetchall()

    return [
        {
            "id": r["id"],
            "claim": r["claim"],
            "category": r["category"],
            "origin": r["origin"],
            "status": r["status"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
