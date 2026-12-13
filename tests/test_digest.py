"""Unit tests for interactive index.html dashboard and Markdown digest generation."""

from datetime import datetime, timedelta
from pathlib import Path

from dc_events.classifier import ET_TZ
from dc_events.digest import render_digest
from dc_events.models import AttendanceMode, Category, Event, EventType, InvitePlatform


def test_render_digest_outputs_interactive_dashboard_and_markdown(tmp_path: Path):
    now = datetime(2026, 12, 6, 8, 0, tzinfo=ET_TZ)
    ev1 = Event(
        id=1,
        title="Capitol Hill Conservative Policy Dinner",
        start_time=now + timedelta(days=2),
        organizer="AEI Young Leaders",
        location="Capitol Hill, Washington, DC",
        event_url="https://partiful.com/e/capitol-dinner-2026",
        rsvp_url="https://partiful.com/e/capitol-dinner-2026",
        invite_platform=InvitePlatform.PARTIFUL,
        category=Category.CONSERVATIVE,
        event_type=EventType.DINNER_RECEPTION,
        attendance_mode=AttendanceMode.IN_PERSON,
        source_name="AI Web Discovery",
        description="Private policy dinner with Hill staff and fellows.",
        relevance_score=96,
    )
    ev2 = Event(
        id=2,
        title="U.S. Chamber Economic Outlook Forum",
        start_time=now + timedelta(days=4),
        organizer="U.S. Chamber of Commerce",
        location="1615 H St NW, Washington, DC",
        event_url="https://www.uschamber.com/events/outlook-forum",
        rsvp_url="https://www.uschamber.com/events/outlook-forum",
        invite_platform=InvitePlatform.ORG_DIRECT,
        category=Category.CORPORATE,
        event_type=EventType.CONVENTION_SUMMIT,
        attendance_mode=AttendanceMode.IN_PERSON,
        source_name="U.S. Chamber of Commerce",
        relevance_score=84,
    )

    dashboard_path = tmp_path / "index.html"
    digest_dir = tmp_path / "digests"
    out = render_digest(
        new_events=[ev1, ev2],
        upcoming_all=[ev1, ev2],
        upcoming_week=[ev1, ev2],
        source_health=[
            {"source_name": "AEI", "ok": 1},
            {"source_name": "U.S. Chamber", "ok": 1},
        ],
        dashboard_path=dashboard_path,
        digest_dir=digest_dir,
        now=now,
    )

    assert out.dashboard_path.exists()
    assert out.md_path.exists()
    assert out.latest_md_path.exists()
    assert out.new_count == 2
    assert out.total_upcoming == 2
    assert out.featured_invite_count == 1
    assert out.new_event_ids == [1, 2]

    html = out.dashboard_path.read_text(encoding="utf-8")
    md = out.md_path.read_text(encoding="utf-8")
    assert "Partiful" in html
    assert "https://partiful.com/e/capitol-dinner-2026" in html
    assert "id=\"searchInput\"" in html
    assert "buildGCalUrl" in html
    assert "downloadIcs" in html
    assert "data-layout=\"agenda\"" in html
    assert "filterToggleBtn" in html
    assert "backToTopBtn" in html
    assert "dc_events_starred_v1" in html
    assert "U.S. Chamber Economic Outlook Forum" in md
