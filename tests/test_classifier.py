"""Unit tests for DC event classification, location filtering, and scoring."""

from datetime import datetime, timedelta

from dc_events.classifier import (
    ET_TZ,
    canonicalize_url,
    classify_attendance_and_location,
    detect_invite_platform,
    enrich_event,
    extract_best_invite_url,
)
from dc_events.models import AttendanceMode, Category, Event, EventType, InvitePlatform


def test_canonicalize_url_strips_tracking_and_normalizes_luma():
    raw = "https://www.luma.com/dc-policy-dinner/?utm_source=twitter&fbclid=abc123&keep=1"
    assert canonicalize_url(raw) == "https://lu.ma/dc-policy-dinner?keep=1"


def test_extract_best_invite_url_prefers_partiful_over_org_page():
    urls = [
        "https://www.aei.org/events/fall-dinner/",
        "https://partiful.com/e/abc123XYZ?utm_medium=share",
        "https://www.eventbrite.com/e/fall-dinner-12345",
    ]
    best, plat = extract_best_invite_url(urls)
    assert plat == InvitePlatform.PARTIFUL
    assert best == "https://partiful.com/e/abc123XYZ"


def test_location_rejects_non_dc_city():
    mode, is_dc = classify_attendance_and_location(
        "Manhattan Institute New York Gala",
        "Cipriani, New York, NY",
        "Annual gala dinner in Manhattan.",
        default_city="Washington, DC",
    )
    assert is_dc is False


def test_location_accepts_dc_in_person_and_hybrid():
    mode_ip, ok_ip = classify_attendance_and_location(
        "Capitol Hill Policy Reception",
        "1789 Massachusetts Ave NW, Washington, DC 20036",
        "Evening cocktail reception.",
    )
    assert ok_ip is True
    assert mode_ip == AttendanceMode.IN_PERSON

    mode_hyb, ok_hyb = classify_attendance_and_location(
        "Bipartisan Energy Forum",
        "Washington, DC",
        "Join us in-person and virtual via livestream.",
    )
    assert ok_hyb is True
    assert mode_hyb == AttendanceMode.HYBRID


def test_enrich_event_filters_virtual_by_default_and_scores_partiful_dinner_high():
    now = datetime(2026, 12, 6, 9, 0, tzinfo=ET_TZ)
    virtual_ev = Event(
        title="Online Webinar on Trade Policy",
        start_time=now + timedelta(days=3),
        event_url="https://www.cato.org/events/trade-webinar",
        source_name="Cato Institute",
        location="Virtual Only (Zoom)",
        description="Zoom webinar only.",
    )
    assert enrich_event(virtual_ev, include_virtual=False, now=now) is None
    kept_virtual = enrich_event(virtual_ev, include_virtual=True, now=now)
    assert kept_virtual is not None
    assert kept_virtual.attendance_mode == AttendanceMode.VIRTUAL

    dinner_ev = Event(
        title="Center-Right Tech & Defense Policy Dinner",
        start_time=now + timedelta(days=4),
        event_url="https://partiful.com/e/dc-dinner-2026",
        source_name="AI Web Discovery",
        organizer="Defense Tech DC & AEI",
        location="Capitol Hill, Washington, DC",
        description="Private dinner and cocktail reception for policy & tech leaders.",
    )
    enriched = enrich_event(dinner_ev, now=now)
    assert enriched is not None
    assert enriched.invite_platform == InvitePlatform.PARTIFUL
    assert enriched.event_type == EventType.DINNER_RECEPTION
    assert enriched.relevance_score >= 90


def test_generic_source_filters_noise_events():
    now = datetime(2026, 12, 6, 9, 0, tzinfo=ET_TZ)
    yoga = Event(
        title="Sunday Rooftop Yoga & Tarot in Washington DC",
        start_time=now + timedelta(days=2),
        event_url="https://www.eventbrite.com/e/rooftop-yoga-111",
        source_name="Eventbrite DC Business",
        location="Washington, DC",
    )
    assert enrich_event(yoga, source_is_generic=True, now=now) is None

    summit = Event(
        title="Washington DC Corporate Finance & Policy Networking Reception",
        start_time=now + timedelta(days=2),
        event_url="https://www.eventbrite.com/e/dc-finance-reception-222",
        source_name="Eventbrite DC Business",
        location="K Street, Washington, DC",
    )
    kept = enrich_event(summit, default_category=Category.CORPORATE, source_is_generic=True, now=now)
    assert kept is not None
    assert kept.category == Category.CORPORATE
    assert detect_invite_platform(kept.rsvp_url) == InvitePlatform.EVENTBRITE


def test_waitlist_does_not_false_match_ai_and_non_dc_chapters_filtered():
    now = datetime(2026, 12, 6, 9, 0, tzinfo=ET_TZ)
    craft = Event(
        title="Weird Girl Crafting Night",
        start_time=now + timedelta(days=2),
        event_url="https://lu.ma/crafting123",
        source_name="Luma Washington DC Hub",
        location="Alexandria, VA",
        description="[Approval/Waitlist]",
    )
    assert enrich_event(craft, source_is_generic=True, now=now) is None

    for title in (
        "2026 Boston Lawyer Chapter Holiday Happy Hour",
        "2026 Orlando Lawyer Chapter Holiday Party",
        "NYC Luncheon feat. John Berlau",
        "Issue Spotting in the West Wing - SLC",
    ):
        chapter = Event(
            title=title,
            start_time=now + timedelta(days=3),
            event_url="https://fedsoc.org/events/example",
            source_name="Federalist Society",
        )
        assert enrich_event(chapter, default_city="Washington, DC", now=now) is None

    ales = Event(
        title="Holiday Ales & Liberty Tales 2026",
        start_time="Dec 16, 2026 6:00 PM EST",  # type: ignore[arg-type]
        event_url="https://rstreet.org/events/holiday-ales",
        source_name="R Street Institute",
    )
    kept_ales = enrich_event(ales, default_category=Category.CONSERVATIVE, now=now)
    assert kept_ales is not None
    assert kept_ales.event_type == EventType.DINNER_RECEPTION

