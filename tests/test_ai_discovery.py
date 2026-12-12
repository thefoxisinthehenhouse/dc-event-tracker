"""Unit tests for Gemini Google Search grounding discovery module."""

from datetime import datetime
from types import SimpleNamespace

from dc_events.ai_discovery import discover_events_with_gemini
from dc_events.classifier import ET_TZ
from dc_events.models import InvitePlatform


def test_ai_discovery_skips_cleanly_without_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    res = discover_events_with_gemini(api_key="")
    assert res["status"] == "skipped"
    assert res["events"] == []


def test_ai_discovery_parses_grounded_json_with_mock_client():
    now = datetime(2026, 12, 12, 9, 0, tzinfo=ET_TZ)

    class FakeInteractions:
        def create(self, *, model, input, tools):
            assert model == "gemini-4-hydrogen"
            assert tools == [{"type": "google_search"}]
            payload = """```json
            [
              {
                "title": "Capitol Hill Holiday Policy Dinner",
                "start_time": "2026-12-18T18:30:00-05:00",
                "organizer": "AEI Young Leaders",
                "location": "Capitol Hill, Washington, DC",
                "event_url": "https://partiful.com/e/capitol-dinner-dec18",
                "rsvp_url": "https://partiful.com/e/capitol-dinner-dec18",
                "category": "conservative",
                "description": "Evening policy dinner and cocktail reception."
              }
            ]
            ```"""
            return SimpleNamespace(output_text=payload)

    fake_client = SimpleNamespace(interactions=FakeInteractions())
    res = discover_events_with_gemini(
        api_key="test-key",
        now=now,
        client_factory=lambda key: fake_client,
    )
    assert res["status"] == "ok"
    assert len(res["events"]) == 3  # 1 returned per batch across 3 batches (deduped downstream in DB)
    assert res["events"][0].invite_platform == InvitePlatform.PARTIFUL
    assert res["events"][0].rsvp_url == "https://partiful.com/e/capitol-dinner-dec18"
