"""Load book names from seed JSON into the book_names table."""

import json
from pathlib import Path


def load_book_names(conn, seed_path: Path) -> None:
    """Load book names from a JSON seed file into the database.

    Idempotent: DELETEs all existing rows and re-inserts from seed data
    within a single transaction, so partial failures leave previous data intact.
    """
    with open(seed_path, "r", encoding="utf-8") as f:
        books = json.load(f)

    conn.execute("DELETE FROM book_names")
    for book in books:
        conn.execute(
            """INSERT INTO book_names
               (book_id, name_en, name_pl, name_he, name_gr,
                abbrev_en, abbrev_pl, mt_order, lxx_order, total_chapters)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (book["book_id"], book["name_en"], book["name_pl"],
             book.get("name_he"), book.get("name_gr"),
             book["abbrev_en"], book["abbrev_pl"],
             book.get("mt_order"), book.get("lxx_order"),
             book["total_chapters"])
        )
    conn.commit()
