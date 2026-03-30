"""Berean CLI — ingestion and server management commands."""

import click
from pathlib import Path


@click.group()
def cli():
    """Berean — Bible Evidence & Research Analysis Network"""
    pass


# ── ingest group ──────────────────────────────────────────────────────────────

@cli.group()
def ingest():
    """Data ingestion commands."""
    pass


@ingest.command("all")
def ingest_all():
    """Run the full ingestion pipeline (download → parse → align → seed)."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR, SEEDS_DIR
    from berean.ingest.download import download_all
    from berean.ingest.book_names import load_book_names
    from berean.ingest.mt import ingest_mt
    from berean.ingest.lxx import ingest_lxx
    from berean.ingest.translations import ingest_translations
    from berean.ingest.verse_map import build_verse_map
    from berean.ingest.catss import ingest_catss
    from berean.ingest.glosses import build_glosses
    from berean.ingest.divergences import load_divergences

    click.echo("=== Berean Ingestion Pipeline ===\n")

    click.echo("Step 1/9: Downloading sources...")
    download_all()

    conn = get_db()

    click.echo("Step 2/9: Loading book names...")
    load_book_names(conn, SEEDS_DIR / "book_names.json")

    click.echo("Step 3/9: Parsing MT (Masoretic Text)...")
    ingest_mt(conn, SOURCES_DIR)

    click.echo("Step 4/9: Parsing LXX (Septuagint)...")
    ingest_lxx(conn, SOURCES_DIR)

    click.echo("Step 5/9: Parsing translations (KJV, BG, Brenton)...")
    ingest_translations(conn, SOURCES_DIR)

    click.echo("Step 6/9: Building verse alignment (MT ↔ LXX)...")
    build_verse_map(conn, overrides_path=SEEDS_DIR / "verse_map_overrides.json")

    click.echo("Step 6.5/9: Parsing CATSS alignment data...")
    ingest_catss(conn, SOURCES_DIR)

    click.echo("Step 7/9: Applying glosses...")
    build_glosses(conn, sources_dir=SOURCES_DIR)

    click.echo("Step 8/9: Seeding divergence index...")
    load_divergences(conn, SEEDS_DIR / "divergences.json")

    conn.close()
    click.echo("\n✓ Ingestion complete!")


# Individual ingestion subcommands
@ingest.command("download")
def ingest_download():
    """Download source data repositories."""
    from berean.ingest.download import download_all
    download_all()
    click.echo("✓ Downloads complete!")


@ingest.command("seeds")
def ingest_seeds():
    """Load seed data (book names, divergences, and claims examples if present)."""
    from berean.db import get_db
    from berean.config import SEEDS_DIR
    from berean.ingest.book_names import load_book_names
    from berean.ingest.divergences import load_divergences
    conn = get_db()
    load_book_names(conn, SEEDS_DIR / "book_names.json")
    load_divergences(conn, SEEDS_DIR / "divergences.json")

    claims_path = SEEDS_DIR / "claims_examples.json"
    if claims_path.exists():
        import json
        from berean.investigate.claims import add_claim, add_coverage
        with open(claims_path, "r", encoding="utf-8") as f:
            examples = json.load(f)
        loaded = 0
        for item in examples:
            claim_id = add_claim(
                conn,
                item["claim"],
                category=item.get("category"),
                origin=item.get("origin"),
            )
            for ref in item.get("coverage", []):
                add_coverage(
                    conn,
                    claim_id,
                    ref if isinstance(ref, str) else ref["reference"],
                    relevance=ref.get("relevance", "directly_relevant")
                    if isinstance(ref, dict)
                    else "directly_relevant",
                )
            loaded += 1
        click.echo(f"✓ Loaded {loaded} example claims from claims_examples.json")

    conn.close()
    click.echo("✓ Seeds loaded!")


@ingest.command("mt")
def ingest_mt_cmd():
    """Parse Masoretic Text from morphhb."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR
    from berean.ingest.mt import ingest_mt as _ingest_mt
    conn = get_db()
    _ingest_mt(conn, SOURCES_DIR)
    conn.close()
    click.echo("✓ MT ingestion complete!")


@ingest.command("lxx")
def ingest_lxx_cmd():
    """Parse Septuagint from Rahlfs-1935."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR
    from berean.ingest.lxx import ingest_lxx as _ingest_lxx
    conn = get_db()
    _ingest_lxx(conn, SOURCES_DIR)
    conn.close()
    click.echo("✓ LXX ingestion complete!")


@ingest.command("translations")
def ingest_translations_cmd():
    """Parse KJV, Biblia Gdańska, and Brenton."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR
    from berean.ingest.translations import ingest_translations as _ingest
    conn = get_db()
    _ingest(conn, SOURCES_DIR)
    conn.close()
    click.echo("✓ Translations ingestion complete!")


@ingest.command("verse-map")
def ingest_verse_map():
    """Build MT↔LXX verse alignment."""
    from berean.db import get_db
    from berean.config import SEEDS_DIR
    from berean.ingest.verse_map import build_verse_map
    conn = get_db()
    build_verse_map(conn, overrides_path=SEEDS_DIR / "verse_map_overrides.json")
    conn.close()
    click.echo("✓ Verse alignment complete!")


@ingest.command("catss")
@click.option("--dry-run", is_flag=True, default=False, help="Print validation report only, no DB writes.")
def ingest_catss_cmd(dry_run):
    """Parse CATSS parallel alignment data (Hebrew ↔ Greek)."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR
    from berean.ingest.catss import ingest_catss
    conn = get_db()
    ingest_catss(conn, SOURCES_DIR, dry_run=dry_run)
    conn.close()
    if not dry_run:
        click.echo("✓ CATSS ingestion complete!")


@ingest.command("glosses")
def ingest_glosses():
    """Apply Strong's Hebrew glosses."""
    from berean.db import get_db
    from berean.config import SOURCES_DIR
    from berean.ingest.glosses import build_glosses
    conn = get_db()
    build_glosses(conn, sources_dir=SOURCES_DIR)
    conn.close()
    click.echo("✓ Glosses applied!")


# ── word study commands ───────────────────────────────────────────────────────

@cli.command("word")
@click.argument("strongs")
@click.option("--lang", default=None, help="Gloss language: en or pl (default: config DEFAULT_LANG).")
@click.option("--limit", default=50, show_default=True, help="Max occurrences to show.")
@click.option("--offset", default=0, show_default=True, help="Pagination offset.")
def word_cmd(strongs, lang, limit, offset):
    """Word study for a Strong's number (e.g. H430 or G2316)."""
    from berean.db import get_db
    from berean.config import DEFAULT_LANG
    from berean.core.wordstudy import word_study

    effective_lang = lang or DEFAULT_LANG
    conn = get_db()
    result = word_study(strongs, conn, lang=effective_lang, limit=limit, offset=offset)
    conn.close()

    gloss = result["gloss"] or "(no gloss)"
    total = result["total_occurrences"]
    click.echo(f"{strongs}  —  {gloss}  ({total} occurrences)")

    if not result["occurrences"]:
        click.echo("  No occurrences found.")
        return

    click.echo("")
    # Table header
    click.echo(f"  {'Reference':<20}  {'Word':<20}  Verse text")
    click.echo("  " + "-" * 80)
    for occ in result["occurrences"]:
        ref = occ["reference"]
        ref_str = f"{ref['book']}.{ref['chapter']}.{ref['verse']}"
        word = occ["word"] or ""
        verse_text = occ["verse_text"] or ""
        # Truncate verse text for terminal readability
        if len(verse_text) > 60:
            verse_text = verse_text[:57] + "..."
        click.echo(f"  {ref_str:<20}  {word:<20}  {verse_text}")

    shown = offset + len(result["occurrences"])
    if shown < total:
        click.echo(f"\n  Showing {offset + 1}–{shown} of {total}. Use --offset to page.")


@cli.command("reverse-map")
@click.argument("strongs")
def reverse_map_cmd(strongs):
    """Show how a Hebrew Strong's number is translated in the LXX (requires CATSS data)."""
    from berean.db import get_db
    from berean.core.wordstudy import reverse_map

    conn = get_db()
    result = reverse_map(strongs, conn)
    conn.close()

    if "note" in result:
        click.echo(f"Note: {result['note']}")
        return

    hebrew_gloss = result["hebrew_gloss"] or "(no gloss)"
    total = result["total_occurrences"]
    click.echo(f"{strongs}  —  {hebrew_gloss}  ({total} aligned occurrences in LXX)")

    if not result["translations"]:
        click.echo("  No translations found.")
        return

    click.echo("")
    click.echo(f"  {'Greek word':<20}  {'Strongs':<10}  {'Count':>6}  {'%':>6}  Examples")
    click.echo("  " + "-" * 70)
    for t in result["translations"]:
        greek_word = t["greek_word"] or "(untranslated)"
        greek_strongs = t["greek_strongs"] or ""
        count = t["count"]
        pct = t["percentage"]
        examples = ", ".join(e["reference"] for e in t["examples"][:2])
        click.echo(f"  {greek_word:<20}  {greek_strongs:<10}  {count:>6}  {pct:>5.1f}%  {examples}")


@cli.command("concept")
@click.argument("concept_name")
@click.option("--lang", default=None, help="Gloss language: en or pl (default: config DEFAULT_LANG).")
def concept_cmd(concept_name, lang):
    """Cross-tradition concept study (MT + LXX results grouped)."""
    from berean.db import get_db
    from berean.config import DEFAULT_LANG
    from berean.core.wordstudy import concept_study

    effective_lang = lang or DEFAULT_LANG
    conn = get_db()
    try:
        result = concept_study(concept_name, conn, lang=effective_lang)
    except ValueError as e:
        click.echo(f"Error: {e}", err=True)
        raise SystemExit(1)
    finally:
        conn.close()

    click.echo(f"Concept: {result['concept']}")
    if result["description"]:
        click.echo(f"Description: {result['description']}")

    def _print_group(label, entries):
        if not entries:
            click.echo(f"\n  {label}: (none)")
            return
        click.echo(f"\n  {label}:")
        for entry in entries:
            gloss = entry["gloss"] or "(no gloss)"
            occ = entry["occurrences"]
            click.echo(f"    {entry['strongs']}  {gloss}  — {occ} occurrence(s)")
            for v in entry["top_verses"][:3]:
                ref = v["reference"]
                ref_str = f"{ref['book']}.{ref['chapter']}.{ref['verse']}"
                verse_text = v["verse_text"] or ""
                if len(verse_text) > 60:
                    verse_text = verse_text[:57] + "..."
                click.echo(f"      {ref_str}: {verse_text}")

    _print_group("MT (Hebrew)", result["mt_results"])
    _print_group("LXX (Greek)", result["lxx_results"])


@cli.command("concepts")
def concepts_cmd():
    """List all available named concepts."""
    from berean.core.wordstudy import list_concepts

    items = list_concepts()
    if not items:
        click.echo("No concepts defined. Add entries to data/seeds/concepts.json.")
        return
    for item in items:
        desc = f"  — {item['description']}" if item["description"] else ""
        click.echo(f"  {item['name']}{desc}")


# ── claim command group ───────────────────────────────────────────────────────

@cli.group("claim")
def claim_group():
    """Claims testing: track research claims and their scriptural coverage."""
    pass


@claim_group.command("add")
@click.argument("text")
@click.option("--category", default=None, help="Claim category (e.g. theological, historical).")
@click.option("--origin", default=None, help="Source/origin of the claim (e.g. podcast, book).")
def claim_add(text, category, origin):
    """Add a new research claim."""
    from berean.db import get_db
    from berean.investigate.claims import add_claim

    conn = get_db()
    claim_id = add_claim(conn, text, category=category, origin=origin)
    conn.close()
    click.echo(f"✓ Claim #{claim_id} added.")


@claim_group.command("add-coverage")
@click.argument("claim_id", type=int)
@click.argument("reference")
@click.option("--relevance", default="directly_relevant",
              help="Relevance level (directly_relevant, indirectly_relevant, etc.).")
def claim_add_coverage(claim_id, reference, relevance):
    """Add a passage reference to a claim's coverage list."""
    from berean.db import get_db
    from berean.investigate.claims import add_coverage

    conn = get_db()
    coverage_id = add_coverage(conn, claim_id, reference, relevance=relevance)
    conn.close()
    click.echo(f"✓ Coverage #{coverage_id} added: {reference} → claim #{claim_id}.")


@claim_group.command("auto-coverage")
@click.argument("claim_id", type=int)
@click.option("--terms", required=True,
              help="Comma-separated gloss terms to search (e.g. 'wolf,lamb,lion').")
def claim_auto_coverage(claim_id, terms):
    """Auto-populate coverage by searching glosses for terms."""
    from berean.db import get_db
    from berean.investigate.claims import auto_coverage

    term_list = [t.strip() for t in terms.split(",") if t.strip()]
    conn = get_db()
    result = auto_coverage(conn, claim_id, term_list)
    conn.close()
    click.echo(f"✓ Added {result['added']} passages, skipped {result['skipped']} already present.")
    if result["references"]:
        for ref in result["references"][:10]:
            click.echo(f"  + {ref}")
        if len(result["references"]) > 10:
            click.echo(f"  ... and {len(result['references']) - 10} more.")


@claim_group.command("examine")
@click.argument("claim_id", type=int)
@click.argument("reference")
@click.option("--direction", required=True,
              help="supports / opposes / ambiguous / unrelated")
@click.option("--analysis", required=True, help="Analytical notes.")
@click.option("--strength", default="moderate",
              help="Evidence strength: strong / moderate / weak (default: moderate).")
@click.option("--evidence-type", default="scripture",
              help="Type of evidence (default: scripture).")
def claim_examine(claim_id, reference, direction, analysis, strength, evidence_type):
    """Record an examination of a passage for a claim."""
    from berean.db import get_db
    from berean.investigate.claims import examine

    conn = get_db()
    exam_id = examine(
        conn, claim_id, reference,
        direction=direction, analysis=analysis,
        strength=strength, evidence_type=evidence_type,
    )
    conn.close()
    click.echo(f"✓ Examination #{exam_id} recorded: {reference} {direction} claim #{claim_id}.")


@claim_group.command("coverage")
@click.argument("claim_id", type=int)
def claim_coverage_cmd(claim_id):
    """Show detailed coverage report for a claim."""
    from berean.db import get_db
    from berean.investigate.claims import claim_coverage_report

    conn = get_db()
    report = claim_coverage_report(conn, claim_id)
    conn.close()

    if report is None:
        click.echo(f"Error: claim #{claim_id} not found.", err=True)
        raise SystemExit(1)

    click.echo(f"Claim #{report['claim_id']}: {report['claim']}")
    click.echo(f"Coverage: {report['examined_passages']}/{report['total_passages']} examined ({report['coverage_pct']}%)")
    click.echo("")

    if not report["entries"]:
        click.echo("  No coverage passages defined.")
        return

    click.echo(f"  {'Reference':<25}  {'Relevance':<20}  {'Examined':<10}  Result")
    click.echo("  " + "-" * 75)
    for e in report["entries"]:
        examined = "yes" if e["examined"] else "no"
        result = e["result"] or ""
        click.echo(f"  {e['reference']:<25}  {e['relevance']:<20}  {examined:<10}  {result}")


@claim_group.command("status")
@click.argument("claim_id", type=int)
def claim_status_cmd(claim_id):
    """Show full status of a claim including examination history."""
    from berean.db import get_db
    from berean.investigate.claims import claim_status

    conn = get_db()
    status = claim_status(conn, claim_id)
    conn.close()

    if status is None:
        click.echo(f"Error: claim #{claim_id} not found.", err=True)
        raise SystemExit(1)

    click.echo(f"Claim #{status['id']}: {status['claim']}")
    click.echo(f"  Category:  {status['category'] or '—'}")
    click.echo(f"  Origin:    {status['origin'] or '—'}")
    click.echo(f"  Status:    {status['status']}")
    click.echo(f"  Coverage:  {status['coverage_examined']}/{status['coverage_total']} ({status['coverage_pct']}%)")
    click.echo(f"  Created:   {status['created_at']}")

    if status["examinations"]:
        click.echo("\n  Examinations:")
        for e in status["examinations"]:
            click.echo(f"    [{e['direction']:>10}] {e['reference']}  ({e['strength']})  {e['analysis'][:60]}")


@claim_group.command("undertested")
def claim_undertested():
    """List all undertested claims (verdict declared but <50% passages examined)."""
    from berean.db import get_db
    from berean.investigate.claims import undertested_claims

    conn = get_db()
    items = undertested_claims(conn)
    conn.close()

    if not items:
        click.echo("No undertested claims found.")
        return

    click.echo(f"{'#':<5}  {'Status':<12}  {'Cov%':>5}  Claim")
    click.echo("-" * 70)
    for item in items:
        pct = f"{item['coverage_pct']}%"
        claim_text = item["claim"]
        if len(claim_text) > 50:
            claim_text = claim_text[:47] + "..."
        click.echo(f"{item['id']:<5}  {item['status'] or '':<12}  {pct:>5}  {claim_text}")


@claim_group.command("list")
@click.option("--status", default=None, help="Filter by status (e.g. testing, verified).")
def claim_list(status):
    """List all research claims."""
    from berean.db import get_db
    from berean.investigate.claims import list_claims

    conn = get_db()
    items = list_claims(conn, status=status)
    conn.close()

    if not items:
        click.echo("No claims found.")
        return

    click.echo(f"{'#':<5}  {'Status':<12}  {'Category':<15}  Claim")
    click.echo("-" * 75)
    for item in items:
        claim_text = item["claim"]
        if len(claim_text) > 45:
            claim_text = claim_text[:42] + "..."
        click.echo(f"{item['id']:<5}  {item['status'] or '':<12}  {item['category'] or '':<15}  {claim_text}")


# ── ATC commands ──────────────────────────────────────────────────────────────

@cli.command("atc")
@click.argument("query")
@click.option("--limit", default=5, help="Max results")
def atc_cmd(query, limit):
    """Search the ATC corpus for Darwin's position on a topic."""
    from berean.core.atc import query_atc

    result = query_atc(query, limit=limit)
    if not result["available"]:
        click.echo(result["message"])
        return

    if not result["results"]:
        click.echo("No ATC results found.")
        return

    for i, r in enumerate(result["results"], 1):
        score_pct = r["score"] * 100
        title = r["title"] or "Untitled"
        chunk = r["chunk_text"][:200]
        click.echo(f"\n[{i}] {title}  ({score_pct:.1f}% match)")
        click.echo(f"    {chunk}...")
        if r.get("url"):
            click.echo(f"    {r['url']}")


# ── serve command ─────────────────────────────────────────────────────────────

@cli.command()
@click.option("--host", default=None, help="Server host (default: from config.toml)")
@click.option("--port", default=None, type=int, help="Server port (default: from config.toml)")
def serve(host, port):
    """Start the Berean web server."""
    import uvicorn
    from berean.config import SERVER_HOST, SERVER_PORT

    h = host or SERVER_HOST
    p = port or SERVER_PORT
    click.echo(f"Starting Berean at http://{h}:{p}")
    uvicorn.run("berean.api.server:app", host=h, port=p, reload=False)
