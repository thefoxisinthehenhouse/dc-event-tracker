"""Command-line interface for DC Event Tracker."""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime
from pathlib import Path

from dc_events.ai_discovery import DEFAULT_GEMINI_MODEL, discover_events_with_gemini
from dc_events.classifier import ET_TZ, enrich_event
from dc_events.config import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_CSV_PATH,
    DEFAULT_DASHBOARD_PATH,
    DEFAULT_DB_PATH,
    DEFAULT_DIGEST_DIR,
    load_config,
)
from dc_events.db import EventStore
from dc_events.digest import render_digest
from dc_events.models import Category, Event
from dc_events.scrapers import run_all_scrapers


def cmd_scan(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config) if args.config else DEFAULT_CONFIG_PATH)
    if args.include_virtual:
        cfg.include_virtual = True

    run_id = uuid.uuid4().hex[:12]
    now = datetime.now(ET_TZ)
    results = run_all_scrapers(cfg, max_workers=args.workers, source_filter=args.source, now=now)

    total_added = 0
    total_updated = 0
    ok_count = 0
    summary_sources: list[dict] = []

    with EventStore(Path(args.db)) as store:
        for res in results:
            if res.ok:
                ok_count += 1
            added, updated = store.upsert_many(res.events, now=now)
            total_added += added
            total_updated += updated
            store.record_scan_run(
                run_id=run_id,
                source_name=res.source_name,
                adapter=res.adapter,
                ok=res.ok,
                events_found=len(res.events),
                http_status=res.http_status,
                error=res.error,
                now=now,
            )
            summary_sources.append(
                {
                    "source": res.source_name,
                    "ok": res.ok,
                    "found": len(res.events),
                    "added": added,
                    "error": res.error,
                }
            )

    payload = {
        "run_id": run_id,
        "sources_total": len(results),
        "sources_ok": ok_count,
        "events_added": total_added,
        "events_updated": total_updated,
        "sources": summary_sources,
    }
    print(json.dumps(payload, indent=2))
    return 0


def cmd_ingest_json(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config) if args.config else DEFAULT_CONFIG_PATH)
    input_path = Path(args.input_file)
    raw = json.loads(input_path.read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else raw.get("events", [])

    now = datetime.now(ET_TZ)
    enriched: list[Event] = []
    skipped = 0

    for item in items:
        if not isinstance(item, dict):
            skipped += 1
            continue
        cat_raw = str(item.get("category") or "general_dc").lower()
        try:
            cat = Category(cat_raw)
        except ValueError:
            cat = Category.GENERAL_DC

        ev_raw = Event(
            title=str(item.get("title") or ""),
            start_time=item.get("start_time") or item.get("date"),
            end_time=item.get("end_time"),
            organizer=str(item.get("organizer") or item.get("host") or ""),
            location=str(item.get("location") or ""),
            event_url=str(item.get("event_url") or item.get("url") or item.get("rsvp_url") or ""),
            rsvp_url=str(item.get("rsvp_url") or item.get("invite_url") or ""),
            source_name=str(item.get("source_name") or "AI Web Discovery"),
            category=cat,
            description=str(item.get("description") or ""),
        )
        candidate_urls = [u for u in [ev_raw.rsvp_url, ev_raw.event_url] if u]
        ev = enrich_event(
            ev_raw,
            default_city=str(item.get("default_city") or "Washington, DC"),
            default_category=cat,
            candidate_invite_urls=candidate_urls,
            source_is_generic=False,
            include_virtual=args.include_virtual or cfg.include_virtual,
            now=now,
        )
        if ev:
            enriched.append(ev)
        else:
            skipped += 1

    with EventStore(Path(args.db)) as store:
        added, updated = store.upsert_many(enriched, now=now)

    print(
        json.dumps(
            {
                "input_items": len(items),
                "accepted": len(enriched),
                "skipped": skipped,
                "added": added,
                "updated": updated,
            },
            indent=2,
        )
    )
    return 0


def cmd_digest(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config) if args.config else DEFAULT_CONFIG_PATH)
    now = datetime.now(ET_TZ)
    dashboard_path = Path(args.dashboard)
    digest_dir = Path(args.digest_dir)
    csv_path = Path(args.csv_path)

    with EventStore(Path(args.db)) as store:
        new_events = store.get_unemailed_upcoming(lookahead_days=args.lookahead, now=now)
        upcoming_all = store.get_upcoming_events(lookahead_days=args.lookahead, now=now)
        upcoming_week = store.get_upcoming_events(lookahead_days=args.upcoming_days, now=now)
        health = store.get_latest_source_health()
        csv_rows = store.export_csv(csv_path, lookahead_days=args.lookahead, now=now)

    out = render_digest(
        new_events=new_events,
        upcoming_all=upcoming_all,
        upcoming_week=upcoming_week,
        source_health=health,
        dashboard_path=dashboard_path,
        digest_dir=digest_dir,
        csv_path=csv_path,
        now=now,
    )

    if args.mark_seen and out.new_event_ids:
        with EventStore(Path(args.db)) as store:
            store.mark_emailed(out.new_event_ids, now=now)

    print(
        json.dumps(
            {
                "title": out.title,
                "dashboard_path": str(out.dashboard_path),
                "md_path": str(out.md_path),
                "latest_md_path": str(out.latest_md_path),
                "csv_path": str(out.csv_path),
                "csv_rows": csv_rows,
                "new_count": out.new_count,
                "total_upcoming": out.total_upcoming,
                "featured_invite_count": out.featured_invite_count,
                "new_event_ids": out.new_event_ids,
            },
            indent=2,
        )
    )
    return 0


def cmd_mark_seen(args: argparse.Namespace) -> int:
    ids = [int(x.strip()) for x in args.ids.split(",") if x.strip()]
    with EventStore(Path(args.db)) as store:
        updated = store.mark_emailed(ids)
    print(json.dumps({"marked_seen": updated, "requested_ids": len(ids)}, indent=2))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    with EventStore(Path(args.db)) as store:
        print(json.dumps(store.get_stats(), indent=2))
    return 0


def cmd_list_queries(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config) if args.config else DEFAULT_CONFIG_PATH)
    print(json.dumps({"ai_discovery_queries": cfg.ai_discovery_queries}, indent=2))
    return 0


def cmd_ai_discover(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config) if args.config else DEFAULT_CONFIG_PATH)
    now = datetime.now(ET_TZ)
    res = discover_events_with_gemini(
        model=args.model,
        include_virtual=args.include_virtual or cfg.include_virtual,
        now=now,
    )
    events = res.pop("events", [])
    added = 0
    updated = 0
    if events:
        with EventStore(Path(args.db)) as store:
            added, updated = store.upsert_many(events, now=now)
    res["added"] = added
    res["updated"] = updated
    print(json.dumps(res, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dc-events", description="DC Moderate, Conservative & Corporate Event Tracker")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to sources.yaml")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Path to SQLite database")

    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Run all enabled DC event scrapers")
    p_scan.add_argument("--workers", type=int, default=6, help="Concurrent scraper threads")
    p_scan.add_argument("--source", default=None, help="Filter sources by substring")
    p_scan.add_argument("--include-virtual", action="store_true", help="Include virtual-only events")
    p_scan.set_defaults(func=cmd_scan)

    p_ingest = sub.add_parser("ingest-json", help="Ingest AI-discovered events from a JSON file")
    p_ingest.add_argument("input_file", help="Path to JSON array or {events: [...]} file")
    p_ingest.add_argument("--include-virtual", action="store_true", help="Include virtual-only events")
    p_ingest.set_defaults(func=cmd_ingest_json)

    p_digest = sub.add_parser("digest", help="Rebuild interactive index.html dashboard, Markdown summary, and CSV")
    p_digest.add_argument("--dashboard", default=str(DEFAULT_DASHBOARD_PATH), help="Path to interactive HTML dashboard")
    p_digest.add_argument("--digest-dir", default=str(DEFAULT_DIGEST_DIR), help="Directory for Markdown archives")
    p_digest.add_argument("--csv-path", default=str(DEFAULT_CSV_PATH), help="Path for CSV export")
    p_digest.add_argument("--lookahead", type=int, default=45, help="Lookahead days for upcoming events")
    p_digest.add_argument("--upcoming-days", type=int, default=7, help="Days for 7-day Markdown summary")
    p_digest.add_argument("--mark-seen", action="store_true", help="Mark new events as seen after rendering")
    p_digest.set_defaults(func=cmd_digest)

    p_mark = sub.add_parser("mark-seen", help="Mark event IDs as seen")
    p_mark.add_argument("--ids", required=True, help="Comma-separated event IDs")
    p_mark.set_defaults(func=cmd_mark_seen)

    p_stats = sub.add_parser("stats", help="Show database and latest scan health statistics")
    p_stats.set_defaults(func=cmd_stats)

    p_queries = sub.add_parser("list-queries", help="Print configured AI discovery queries")
    p_queries.set_defaults(func=cmd_list_queries)

    p_ai = sub.add_parser("ai-discover", help="Run optional Gemini Google Search grounding discovery (uses GEMINI_API_KEY)")
    p_ai.add_argument("--model", default=DEFAULT_GEMINI_MODEL, help="Gemini model name")
    p_ai.add_argument("--include-virtual", action="store_true", help="Include virtual-only events")
    p_ai.set_defaults(func=cmd_ai_discover)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
