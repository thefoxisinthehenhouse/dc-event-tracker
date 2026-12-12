"""Unit tests for Structured, Luma, and Eventbrite scrapers using HTML/JSON fixtures."""

import json
from datetime import datetime

from dc_events.classifier import ET_TZ
from dc_events.config import AppConfig
from dc_events.models import Category, EventType, InvitePlatform, SourceConfig
from dc_events.scrapers.eventbrite import EventbriteScraper
from dc_events.scrapers.luma import LumaScraper
from dc_events.scrapers.structured import StructuredOrgScraper


def _dummy_app_config() -> AppConfig:
    return AppConfig(
        timezone="America/New_York",
        default_lookahead_days=30,
        digest_lookahead_days=14,
        include_virtual=False,
        max_detail_fetches_per_source=0,
        request_timeout_seconds=10,
        sources=[],
        ai_discovery_queries=[],
    )


def test_structured_scraper_parses_json_ld():
    now = datetime(2026, 12, 6, 8, 0, tzinfo=ET_TZ)
    html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "Event",
      "name": "Bipartisan AI & Energy Summit Dinner",
      "startDate": "2026-12-12T18:30:00-05:00",
      "url": "https://bipartisanpolicy.org/event/ai-energy-summit/",
      "location": {
        "@type": "Place",
        "name": "BPC Headquarters",
        "address": {
          "streetAddress": "1225 Eye St NW",
          "addressLocality": "Washington",
          "addressRegion": "DC"
        }
      },
      "offers": {
        "@type": "Offer",
        "url": "https://bpc-summit.splashthat.com"
      }
    }
    </script>
    </head><body></body></html>
    """
    src = SourceConfig(
        name="Bipartisan Policy Center",
        adapter="structured",
        url="https://bipartisanpolicy.org/events/",
        category=Category.MODERATE,
    )
    scraper = StructuredOrgScraper(src, _dummy_app_config())
    events = scraper.parse_listing(html, base_url=src.url, now=now)
    assert len(events) == 1
    ev = events[0]
    assert ev.title == "Bipartisan AI & Energy Summit Dinner"
    assert ev.invite_platform == InvitePlatform.SPLASHTHAT
    assert ev.event_type == EventType.DINNER_RECEPTION


def test_structured_scraper_extracts_partiful_from_html_card():
    now = datetime(2026, 12, 6, 8, 0, tzinfo=ET_TZ)
    html = """
    <html><body>
      <article class="event-card">
        <h3><a href="/events/holiday-happy-hour">Young Conservatives Holiday Happy Hour</a></h3>
        <time datetime="2026-12-15T18:00:00-05:00">Dec 15, 2026 6:00 PM</time>
        <p>Join us on Capitol Hill, Washington, DC for drinks and networking.
        <a href="https://partiful.com/e/capitol-hill-hh-2026">RSVP on Partiful</a></p>
      </article>
    </body></html>
    """
    src = SourceConfig(
        name="America's Future",
        adapter="structured",
        url="https://americasfuture.org/events/",
        category=Category.CONSERVATIVE,
    )
    scraper = StructuredOrgScraper(src, _dummy_app_config())
    events = scraper.parse_listing(html, base_url=src.url, now=now)
    assert len(events) == 1
    assert events[0].invite_platform == InvitePlatform.PARTIFUL
    assert events[0].rsvp_url == "https://partiful.com/e/capitol-hill-hh-2026"


def test_luma_scraper_parses_next_data_and_filters_noise():
    now = datetime(2026, 12, 6, 8, 0, tzinfo=ET_TZ)
    next_data = {
        "props": {
            "pageProps": {
                "initialData": {
                    "data": {
                        "events": [
                            {
                                "event": {
                                    "name": "Defense Tech DC Founders & Hill Staff Dinner",
                                    "start_at": "2026-12-14T23:00:00Z",
                                    "url": "defense-tech-dc-dinner",
                                    "geo_address_info": {"city_state": "Washington, DC"},
                                    "require_approval": True,
                                },
                                "hosts": [{"name": "STATION DC"}],
                            },
                            {
                                "event": {
                                    "name": "Sunday Morning Yoga & Crochet Circle",
                                    "start_at": "2026-12-14T15:00:00Z",
                                    "url": "dc-yoga-crochet",
                                    "geo_address_info": {"city_state": "Washington, DC"},
                                },
                                "hosts": [{"name": "Local Yoga"}],
                            },
                        ]
                    }
                }
            }
        }
    }
    html = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(next_data)}</script></body></html>'
    src = SourceConfig(
        name="Luma Washington DC Hub",
        adapter="luma",
        url="https://lu.ma/dc",
        category=Category.TECH_POLICY,
    )
    scraper = LumaScraper(src, _dummy_app_config())
    events = scraper.parse_html(html, base_url=src.url, now=now)
    assert len(events) == 1
    assert events[0].title == "Defense Tech DC Founders & Hill Staff Dinner"
    assert events[0].invite_platform == InvitePlatform.LUMA
    assert events[0].rsvp_url == "https://lu.ma/defense-tech-dc-dinner"


def test_eventbrite_scraper_parses_itemlist_json_ld():
    now = datetime(2026, 12, 6, 8, 0, tzinfo=ET_TZ)
    html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "ItemList",
      "itemListElement": [
        {
          "@type": "ListItem",
          "position": 1,
          "item": {
            "@type": "Event",
            "name": "DC Corporate Trade & Policy Executive Reception",
            "startDate": "2026-12-16T18:00:00-05:00",
            "url": "https://www.eventbrite.com/e/dc-trade-reception-tickets-99999",
            "location": {
              "@type": "Place",
              "name": "National Press Club",
              "address": {"addressLocality": "Washington", "addressRegion": "DC"}
            }
          }
        },
        {
          "@type": "ListItem",
          "position": 2,
          "item": {
            "@type": "Event",
            "name": "Paint and Sip Karaoke Night",
            "startDate": "2026-12-16T20:00:00-05:00",
            "url": "https://www.eventbrite.com/e/paint-sip-11111",
            "location": {"@type": "Place", "name": "Washington, DC"}
          }
        }
      ]
    }
    </script>
    </head><body></body></html>
    """
    src = SourceConfig(
        name="Eventbrite DC Business",
        adapter="eventbrite",
        url="https://www.eventbrite.com/d/dc--washington/business--events/",
        category=Category.CORPORATE,
    )
    scraper = EventbriteScraper(src, _dummy_app_config())
    events = scraper.parse_html(html, base_url=src.url, now=now)
    assert len(events) == 1
    assert events[0].invite_platform == InvitePlatform.EVENTBRITE
    assert events[0].event_type == EventType.DINNER_RECEPTION


def test_structured_scraper_parses_anchor_wrapped_event_cards():
    now = datetime(2026, 12, 12, 8, 0, tzinfo=ET_TZ)
    html = """
    <html><body>
      <div class="list">
        <a href="/events/dc-energy-reception-2026">
          UPCOMING Washington DC Clean Energy Policy Reception December 18, 2026
        </a>
        <a href="https://events.semafor.com/abudhabi-forum">
          UPCOMING Global Summit: Abu Dhabi December 19, 2026
        </a>
      </div>
    </body></html>
    """
    src = SourceConfig(
        name="Third Way",
        adapter="structured",
        url="https://www.thirdway.org/events",
        category=Category.MODERATE,
    )
    scraper = StructuredOrgScraper(src, _dummy_app_config())
    events = scraper.parse_listing(html, base_url=src.url, now=now)
    assert len(events) == 1
    assert "Clean Energy Policy Reception" in events[0].title
    assert events[0].event_type == EventType.DINNER_RECEPTION

