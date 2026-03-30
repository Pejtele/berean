#!/usr/bin/env python3
"""
Batch-translate English Strong's glosses to Polish using a local Ollama model.

Usage:
    python scripts/batch_translate_glosses.py              # Full run
    python scripts/batch_translate_glosses.py --dry-run    # Show what would be translated
    python scripts/batch_translate_glosses.py --limit 100  # Translate first 100 only
    python scripts/batch_translate_glosses.py --table lxx  # Only LXX glosses

Uses mistral-small by default (no thinking mode, strong multilingual).
Saves progress after every batch — safe to interrupt and resume.
"""

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from berean.config import DB_PATH, LLM_BASE_URL, LLM_MODEL

BATCH_SIZE = 20  # Commit after every N translations
DEFAULT_MODEL = "huihui_ai/mistral-small-abliterated:24b-instruct-2501-q4_K_M"


def get_ollama_translation(english_gloss: str, strongs: str, base_url: str, model: str) -> str:
    """Send a single gloss to Ollama for translation. Returns Polish text."""
    import requests

    # Strip the /v1 suffix if present — Ollama's native API doesn't use it
    api_url = base_url.rstrip("/")
    if api_url.endswith("/v1"):
        api_url = api_url[:-3]

    prompt = (
        f"Translate this biblical Hebrew/Greek lexicon entry to Polish. "
        f"Return ONLY the Polish translation — no explanation, no Strong's number, no original language text. "
        f"Keep it concise (one line). If multiple meanings, separate with semicolon.\n\n"
        f"Strong's: {strongs}\n"
        f"English: {english_gloss}"
    )

    try:
        resp = requests.post(
            f"{api_url}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.1, "num_predict": 200},
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        result = data.get("response", "").strip()
        # Clean up: remove quotes, leading dashes, "Polish:" prefix, thinking tags
        for prefix in ["Polish:", "PL:", "-", '"', "'"]:
            if result.startswith(prefix):
                result = result[len(prefix):].strip()
        if result.endswith('"') or result.endswith("'"):
            result = result[:-1].strip()
        # Remove <think>...</think> blocks (Qwen3 thinking mode)
        import re
        result = re.sub(r'<think>.*?</think>', '', result, flags=re.DOTALL).strip()
        return result
    except Exception as e:
        print(f"  ERROR translating {strongs}: {e}", file=sys.stderr)
        return ""


def get_untranslated(conn: sqlite3.Connection, table: str, limit: int = 0) -> list[dict]:
    """Get Strong's numbers that have English glosses but no Polish glosses."""
    if table == "mt":
        query = """
            SELECT DISTINCT strongs_number AS strongs, gloss_en
            FROM words_mt
            WHERE gloss_en IS NOT NULL AND gloss_en != ''
              AND (gloss_pl IS NULL OR gloss_pl = '')
              AND strongs_number IS NOT NULL
            ORDER BY strongs_number
        """
    else:
        query = """
            SELECT DISTINCT lxx_strongs_number AS strongs, gloss_en
            FROM words_lxx
            WHERE gloss_en IS NOT NULL AND gloss_en != ''
              AND (gloss_pl IS NULL OR gloss_pl = '')
              AND lxx_strongs_number IS NOT NULL
            ORDER BY lxx_strongs_number
        """

    if limit > 0:
        query += f" LIMIT {limit}"

    return [dict(r) for r in conn.execute(query).fetchall()]


def save_gloss(conn: sqlite3.Connection, table: str, strongs: str, gloss_pl: str):
    """Update the Polish gloss for all rows with this Strong's number."""
    if table == "mt":
        conn.execute(
            "UPDATE words_mt SET gloss_pl = ? WHERE strongs_number = ?",
            (gloss_pl, strongs),
        )
    else:
        conn.execute(
            "UPDATE words_lxx SET gloss_pl = ? WHERE lxx_strongs_number = ?",
            (gloss_pl, strongs),
        )


def main():
    parser = argparse.ArgumentParser(description="Batch-translate glosses to Polish")
    parser.add_argument("--dry-run", action="store_true", help="Show count without translating")
    parser.add_argument("--limit", type=int, default=0, help="Max glosses to translate (0=all)")
    parser.add_argument("--table", choices=["mt", "lxx", "both"], default="both", help="Which table")
    parser.add_argument("--model", type=str, default=None, help="Override Ollama model name")
    args = parser.parse_args()

    model = args.model or DEFAULT_MODEL
    base_url = LLM_BASE_URL

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")

    tables = ["mt", "lxx"] if args.table == "both" else [args.table]

    for table in tables:
        entries = get_untranslated(conn, table, args.limit)
        label = "Hebrew (MT)" if table == "mt" else "Greek (LXX)"
        print(f"\n{'='*60}")
        print(f"  {label}: {len(entries)} glosses to translate")
        print(f"  Model: {model}")
        print(f"{'='*60}")

        if args.dry_run:
            for e in entries[:10]:
                print(f"  {e['strongs']:8s}  {e['gloss_en'][:60]}")
            if len(entries) > 10:
                print(f"  ... and {len(entries) - 10} more")
            continue

        if not entries:
            print("  All glosses already translated!")
            continue

        start_time = time.time()
        success = 0
        failed = 0

        for i, entry in enumerate(entries):
            strongs = entry["strongs"]
            en = entry["gloss_en"]

            # Translate
            pl = get_ollama_translation(en, strongs, base_url, model)

            if pl:
                save_gloss(conn, table, strongs, pl)
                success += 1
            else:
                failed += 1

            # Commit in batches
            if (i + 1) % BATCH_SIZE == 0:
                conn.commit()
                elapsed = time.time() - start_time
                rate = (i + 1) / elapsed
                remaining = (len(entries) - i - 1) / rate if rate > 0 else 0
                print(f"  [{i+1}/{len(entries)}] {strongs}: {pl[:50] if pl else 'FAILED'}"
                      f"  ({rate:.1f}/sec, ~{remaining/60:.0f}min left)")

        conn.commit()
        elapsed = time.time() - start_time
        print(f"\n  Done: {success} translated, {failed} failed in {elapsed:.0f}s")

    conn.close()


if __name__ == "__main__":
    main()
