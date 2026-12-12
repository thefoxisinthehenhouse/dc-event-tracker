"""Unit tests for SQLite persistence and cross-source deduplication."""

from datetime import datetime, timedelta
from pathlib import Path

from dc_events.classifier import ET_TZ, enrich_event
from dc_events.db import EventStore
from dc_events.models import Category, Event, InvitePlatform


def test_deduplication_and_partiful_invite_upgrade(tmp_path: Path):
    db_path = tmp_path / "events.db"
    now = datetime(2026, 12, 6, 8, 0, tzinfo=ET_TZ)
    ev_time = now + timedelta(days=5)

    ev_org = enrich_event(
        Event(
            title="AEI Winter Policy Reception",
            start_time=ev_time,
            event_url="https://www.aei.org/events/winter-policy-reception/",
            source_name="American Enterprise Institute (AEI)",
            organizer="AEI",
            location="1789 Massachusetts Ave NW, Washington, DC",
            category=Category.CONSERVATIVE,
        ),
        now=now,
    )
    assert ev_org is not None

    # Same event discovered via Partiful on another source
    ev_partiful = enrich_event(
        Event(
            title="AEI Winter Policy Reception",
            start_time=ev_time,
            event_url="https://partiful.com/e/aei-winter-2026",
            rsvp_url="https://partiful.com/e/aei-winter-2026",
            source_name="AI Web Discovery",
            organizer="AEI",
            location="1789 Massachusetts Ave NW, Washington, DC 20036",
            category=Category.CONSERVATIVE,
        ),
        now=now,
    )
    assert ev_partiful is not None

    with EventStore(db_path) as store:
        id1, is_new1 = store.upsert_event(ev_org, now=now)
        id2, is_new2 = store.upsert_event(ev_partiful, now=now)

        assert is_new1 is True
        assert is_new2 is False
        assert id1 == id2

        unemailed = store.get_unemailed_upcoming(now=now)
        assert len(unemailed) == 1
        assert unemailed[0].invite_platform == InvitePlatform.PARTIFUL
        assert unemailed[0].rsvp_url == "https://partiful.com/e/aei-winter-2026"
        assert "AI Web Discovery" in unemailed[0].extra_sources

        # Mark emailed and verify it no longer shows as unemailed
        marked = store.mark_emailed([id1], now=now)
        assert marked == 1
        assert store.get_unemailed_upcoming(now=now) == []

        # Still appears in upcoming 14-day schedule
        upcoming = store.get_upcoming_events(lookahead_days=14, now=now)
        assert len(upcoming) == 1

        csv_path = tmp_path / "events.csv"
        rows = store.export_csv(csv_path, now=now)
        assert rows == 1
        assert "partiful.com/e/aei-winter-2026" in csv_path.read_text(encoding="utf-8")
