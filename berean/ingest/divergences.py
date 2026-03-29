"""Load textual divergences from seed JSON into the divergences table."""

import json
from pathlib import Path


def load_divergences(conn, seed_path: Path) -> None:
    """Load MT/LXX divergence entries from a JSON seed file into the database.

    Idempotent: DELETEs all existing rows and re-inserts from seed data
    within a single transaction, so partial failures leave previous data intact.

    Each entry in the JSON must supply all 15 non-id columns of the divergences
    table:
        reference, category, mt_reading, mt_reading_pl, lxx_reading,
        lxx_reading_pl, dss_witness, targum_reading, sp_reading,
        nt_citation, nt_follows, scholarly_consensus, scholarly_consensus_pl,
        notes, notes_pl
    """
    with open(seed_path, "r", encoding="utf-8") as f:
        entries = json.load(f)

    conn.execute("DELETE FROM divergences")
    for entry in entries:
        conn.execute(
            """INSERT INTO divergences
               (reference, category, mt_reading, mt_reading_pl,
                lxx_reading, lxx_reading_pl, dss_witness, targum_reading,
                sp_reading, nt_citation, nt_follows, scholarly_consensus,
                scholarly_consensus_pl, notes, notes_pl)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                entry["reference"],
                entry["category"],
                entry.get("mt_reading"),
                entry.get("mt_reading_pl", ""),
                entry.get("lxx_reading"),
                entry.get("lxx_reading_pl", ""),
                entry.get("dss_witness"),
                entry.get("targum_reading"),
                entry.get("sp_reading"),
                entry.get("nt_citation"),
                entry.get("nt_follows"),
                entry.get("scholarly_consensus"),
                entry.get("scholarly_consensus_pl", ""),
                entry.get("notes"),
                entry.get("notes_pl", ""),
            ),
        )
    conn.commit()
