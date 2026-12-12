"""SQLite persistence, cross-source deduplication, and scan health tracking."""

from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from dc_events.classifier import ET_TZ, parse_datetime_et
from dc_events.models import AttendanceMode, Category, Event, EventType, InvitePlatform


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_url TEXT NOT NULL UNIQUE,
    fingerprint TEXT NOT NULL,
    title TEXT NOT NULL,
    start_time TEXT,
    end_time TEXT,
    organizer TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    event_url TEXT NOT NULL,
    rsvp_url TEXT NOT NULL DEFAULT '',
    invite_platform TEXT NOT NULL DEFAULT 'org_direct',
    category TEXT NOT NULL DEFAULT 'general_dc',
    event_type TEXT NOT NULL DEFAULT 'other',
    attendance_mode TEXT NOT NULL DEFAULT 'unknown',
    source_name TEXT NOT NULL,
    extra_sources TEXT NOT NULL DEFAULT '[]',
    description TEXT NOT NULL DEFAULT '',
    relevance_score INTEGER NOT NULL DEFAULT 50,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    emailed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_events_fingerprint ON events (fingerprint);
CREATE INDEX IF NOT EXISTS idx_events_start_time ON events (start_time);
CREATE INDEX IF NOT EXISTS idx_events_emailed_at ON events (emailed_at);

CREATE TABLE IF NOT EXISTS scan_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    adapter TEXT NOT NULL,
    ok INTEGER NOT NULL,
    events_found INTEGER NOT NULL DEFAULT 0,
    http_status INTEGER,
    error TEXT NOT NULL DEFAULT '',
    ran_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_scan_runs_ran_at ON scan_runs (ran_at);
"""


class EventStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=DELETE;")
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> EventStore:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def upsert_event(self, event: Event, now: datetime | None = None) -> tuple[int, bool]:
        """Insert or merge an event. Returns (event_id, is_new)."""
        now_iso = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()

        existing = self.conn.execute(
            "SELECT * FROM events WHERE canonical_url = ? OR fingerprint = ? LIMIT 1",
            (event.canonical_url, event.fingerprint),
        ).fetchone()

        if existing is None:
            cur = self.conn.execute(
                """
                INSERT INTO events (
                    canonical_url, fingerprint, title, start_time, end_time,
                    organizer, location, event_url, rsvp_url, invite_platform,
                    category, event_type, attendance_mode, source_name,
                    extra_sources, description, relevance_score,
                    first_seen_at, last_seen_at, emailed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    event.canonical_url,
                    event.fingerprint,
                    event.title,
                    event.start_time.isoformat() if event.start_time else None,
                    event.end_time.isoformat() if event.end_time else None,
                    event.organizer,
                    event.location,
                    event.event_url,
                    event.rsvp_url,
                    event.invite_platform.value,
                    event.category.value,
                    event.event_type.value,
                    event.attendance_mode.value,
                    event.source_name,
                    json.dumps(event.extra_sources),
                    event.description,
                    event.relevance_score,
                    now_iso,
                    now_iso,
                ),
            )
            self.conn.commit()
            return int(cur.lastrowid), True

        # Merge duplicate: upgrade invite_platform / rsvp_url if higher priority
        existing_platform = InvitePlatform(existing["invite_platform"])
        rsvp_url = existing["rsvp_url"]
        invite_platform = existing_platform
        if event.invite_platform.priority > existing_platform.priority and event.rsvp_url:
            rsvp_url = event.rsvp_url
            invite_platform = event.invite_platform
        elif not rsvp_url and event.rsvp_url:
            rsvp_url = event.rsvp_url
            invite_platform = event.invite_platform

        extra_sources: list[str] = json.loads(existing["extra_sources"] or "[]")
        if event.source_name != existing["source_name"] and event.source_name not in extra_sources:
            extra_sources.append(event.source_name)

        location = existing["location"]
        if len(event.location) > len(location):
            location = event.location

        description = existing["description"]
        if len(event.description) > len(description):
            description = event.description

        start_time_iso = existing["start_time"] or (event.start_time.isoformat() if event.start_time else None)
        end_time_iso = existing["end_time"] or (event.end_time.isoformat() if event.end_time else None)
        relevance_score = max(int(existing["relevance_score"]), int(event.relevance_score))

        # Upgrade attendance_mode if previously unknown
        attendance_mode = existing["attendance_mode"]
        if attendance_mode == AttendanceMode.UNKNOWN.value and event.attendance_mode != AttendanceMode.UNKNOWN:
            attendance_mode = event.attendance_mode.value

        # Upgrade category if previously general_dc
        category = existing["category"]
        if category == Category.GENERAL_DC.value and event.category != Category.GENERAL_DC:
            category = event.category.value

        self.conn.execute(
            """
            UPDATE events
            SET start_time = ?,
                end_time = ?,
                location = ?,
                rsvp_url = ?,
                invite_platform = ?,
                category = ?,
                attendance_mode = ?,
                extra_sources = ?,
                description = ?,
                relevance_score = ?,
                last_seen_at = ?
            WHERE id = ?
            """,
            (
                start_time_iso,
                end_time_iso,
                location,
                rsvp_url,
                invite_platform.value,
                category,
                attendance_mode,
                json.dumps(extra_sources),
                description,
                relevance_score,
                now_iso,
                existing["id"],
            ),
        )
        self.conn.commit()
        return int(existing["id"]), False

    def upsert_many(self, events: Iterable[Event], now: datetime | None = None) -> tuple[int, int]:
        added = 0
        updated = 0
        for ev in events:
            _, is_new = self.upsert_event(ev, now=now)
            if is_new:
                added += 1
            else:
                updated += 1
        return added, updated

    def record_scan_run(
        self,
        run_id: str,
        source_name: str,
        adapter: str,
        ok: bool,
        events_found: int,
        http_status: int | None = None,
        error: str = "",
        now: datetime | None = None,
    ) -> None:
        now_iso = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        self.conn.execute(
            """
            INSERT INTO scan_runs (run_id, source_name, adapter, ok, events_found, http_status, error, ran_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, source_name, adapter, 1 if ok else 0, events_found, http_status, error[:300], now_iso),
        )
        self.conn.commit()

    def _row_to_event(self, row: sqlite3.Row) -> Event:
        return Event(
            id=int(row["id"]),
            title=row["title"],
            start_time=parse_datetime_et(row["start_time"]),
            end_time=parse_datetime_et(row["end_time"]),
            organizer=row["organizer"],
            location=row["location"],
            event_url=row["event_url"],
            rsvp_url=row["rsvp_url"],
            invite_platform=InvitePlatform(row["invite_platform"]),
            category=Category(row["category"]),
            event_type=EventType(row["event_type"]),
            attendance_mode=AttendanceMode(row["attendance_mode"]),
            source_name=row["source_name"],
            extra_sources=json.loads(row["extra_sources"] or "[]"),
            description=row["description"],
            relevance_score=int(row["relevance_score"]),
            canonical_url=row["canonical_url"],
            fingerprint=row["fingerprint"],
            first_seen_at=parse_datetime_et(row["first_seen_at"]),
            last_seen_at=parse_datetime_et(row["last_seen_at"]),
            emailed_at=parse_datetime_et(row["emailed_at"]),
        )

    def get_unemailed_upcoming(self, lookahead_days: int = 45, now: datetime | None = None) -> list[Event]:
        ref = (now or datetime.now(ET_TZ)).astimezone(ET_TZ)
        cutoff_past = ref - timedelta(hours=4)
        cutoff_future = ref + timedelta(days=lookahead_days)

        rows = self.conn.execute(
            "SELECT * FROM events WHERE emailed_at IS NULL ORDER BY relevance_score DESC, start_time ASC"
        ).fetchall()
        results: list[Event] = []
        for row in rows:
            ev = self._row_to_event(row)
            if ev.start_time is None or (cutoff_past <= ev.start_time <= cutoff_future):
                results.append(ev)
        return results

    def get_upcoming_events(
        self,
        lookahead_days: int = 14,
        only_emailed: bool = False,
        now: datetime | None = None,
    ) -> list[Event]:
        ref = (now or datetime.now(ET_TZ)).astimezone(ET_TZ)
        cutoff_past = ref - timedelta(hours=2)
        cutoff_future = ref + timedelta(days=lookahead_days)

        sql = "SELECT * FROM events"
        if only_emailed:
            sql += " WHERE emailed_at IS NOT NULL"
        sql += " ORDER BY start_time ASC, relevance_score DESC"

        rows = self.conn.execute(sql).fetchall()
        results: list[Event] = []
        for row in rows:
            ev = self._row_to_event(row)
            if ev.start_time is not None and cutoff_past <= ev.start_time <= cutoff_future:
                results.append(ev)
        return results

    def mark_emailed(self, event_ids: Iterable[int], now: datetime | None = None) -> int:
        ids = [int(i) for i in event_ids]
        if not ids:
            return 0
        now_iso = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        placeholders = ",".join("?" for _ in ids)
        cur = self.conn.execute(
            f"UPDATE events SET emailed_at = ? WHERE id IN ({placeholders}) AND emailed_at IS NULL",
            [now_iso, *ids],
        )
        self.conn.commit()
        return cur.rowcount

    def get_latest_source_health(self) -> list[dict]:
        row = self.conn.execute("SELECT run_id FROM scan_runs ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            return []
        run_id = row["run_id"]
        rows = self.conn.execute(
            "SELECT source_name, adapter, ok, events_found, http_status, error, ran_at FROM scan_runs WHERE run_id = ? ORDER BY source_name",
            (run_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_stats(self, now: datetime | None = None) -> dict:
        total = self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        unemailed = len(self.get_unemailed_upcoming(now=now))
        upcoming_14 = len(self.get_upcoming_events(lookahead_days=14, now=now))
        by_platform = {
            r["invite_platform"]: r["c"]
            for r in self.conn.execute(
                "SELECT invite_platform, COUNT(*) as c FROM events GROUP BY invite_platform"
            ).fetchall()
        }
        by_category = {
            r["category"]: r["c"]
            for r in self.conn.execute(
                "SELECT category, COUNT(*) as c FROM events GROUP BY category"
            ).fetchall()
        }
        return {
            "total_events": total,
            "unemailed_upcoming": unemailed,
            "upcoming_14_days": upcoming_14,
            "by_platform": by_platform,
            "by_category": by_category,
            "latest_scan_health": self.get_latest_source_health(),
        }

    def export_csv(self, csv_path: Path, lookahead_days: int = 45, now: datetime | None = None) -> int:
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        events = self.get_upcoming_events(lookahead_days=lookahead_days, now=now)
        # Also include TBD-date unemailed events
        seen_ids = {e.id for e in events}
        for ev in self.get_unemailed_upcoming(lookahead_days=lookahead_days, now=now):
            if ev.id not in seen_ids:
                events.append(ev)

        fieldnames = [
            "id",
            "date_display",
            "start_time",
            "title",
            "organizer",
            "category_label",
            "event_type_label",
            "invite_platform_label",
            "attendance_label",
            "location",
            "primary_link",
            "event_url",
            "relevance_score",
            "source_name",
            "emailed_at",
        ]
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for ev in events:
                d = ev.to_dict()
                writer.writerow({k: d.get(k, "") for k in fieldnames})
        return len(events)
