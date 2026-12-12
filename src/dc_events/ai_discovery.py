"""Optional Gemini API (Google Search grounding) discovery for Partiful, SplashThat & WAF-blocked DC orgs."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any

from dc_events.classifier import ET_TZ, enrich_event
from dc_events.models import Category, Event

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"

DISCOVERY_BATCHES = [
    (
        "social_invites",
        "Find real, upcoming in-person Washington, D.C. / DMV dinners, happy hours, receptions, and networking mixers "
        "in the next 30 days (especially with direct Partiful `partiful.com/e/...`, Luma `lu.ma/...`, SplashThat "
        "`*.splashthat.com`, or Eventbrite `eventbrite.com/e/...` invite links) hosted by moderate, conservative, "
        "bipartisan, defense-tech, corporate, or Capitol Hill policy groups.",
    ),
    (
        "conservative_think_tanks",
        "Find real, upcoming in-person or hybrid Washington, D.C. events, receptions, dinners, book talks, and forums "
        "in the next 30 days hosted by AEI (American Enterprise Institute), The Heritage Foundation, FDD (Foundation for "
        "Defense of Democracies), Independent Women's Forum (IWF), Capitol Hill Club, Manhattan Institute DC, and "
        "Federalist Society DC.",
    ),
    (
        "corporate_media_moderate",
        "Find real, upcoming in-person or hybrid Washington, D.C. summits, dinners, receptions, and executive forums "
        "in the next 30 days hosted by POLITICO Live, Axios Live, Punchbowl News, U.S. Chamber of Commerce, "
        "Economic Club of Washington D.C., Atlantic Council, Bipartisan Policy Center, and Aspen Institute DC.",
    ),
]


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    if not text:
        return []
    # Prefer fenced ```json ... ``` blocks
    fenced = re.findall(r"```(?:json)?\s*(\[[\s\S]*?\])\s*```", text, flags=re.IGNORECASE)
    candidates = fenced + [text.strip()]
    # Also find outermost [...] substring
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    for cand in candidates:
        try:
            parsed = json.loads(cand)
            if isinstance(parsed, list):
                return [item for item in parsed if isinstance(item, dict)]
        except json.JSONDecodeError:
            continue
    return []


def _build_batch_prompt(batch_goal: str, today_str: str) -> str:
    return (
        f"Today's date is {today_str} (Eastern Time).\n"
        f"Task: {batch_goal}\n\n"
        "Requirements:\n"
        "- Use Google Search to find ONLY real, verified upcoming events on or after today in Washington, D.C. / DMV.\n"
        "- Do NOT invent URLs, dates, or events. If you cannot verify an event URL, omit it.\n"
        "- Prefer direct RSVP links (partiful.com/e/..., lu.ma/..., *.splashthat.com, eventbrite.com/e/...) when available; "
        "otherwise use the organization's exact event page URL (if multiple events share a calendar page, append `?event=<slug>`).\n"
        "- Return ONLY a valid JSON array (no prose before or after) of objects with these exact keys:\n"
        '  `title`, `start_time` (ISO-8601 e.g. "2026-12-18T18:00:00-05:00"), `organizer`, `location`, '
        '`event_url`, `rsvp_url`, `category` (one of "conservative", "moderate", "corporate", "tech_policy"), '
        '`description` (1-2 sentences).\n'
        "- Return `[]` if no verified upcoming events are found."
    )


def discover_events_with_gemini(
    *,
    api_key: str | None = None,
    model: str = DEFAULT_GEMINI_MODEL,
    include_virtual: bool = False,
    now: datetime | None = None,
    client_factory=None,
) -> dict[str, Any]:
    """Run Search-grounded Gemini discovery batches and return enriched Events + status summary."""
    key = (api_key or os.getenv("GEMINI_API_KEY") or "").strip()
    if not key:
        return {
            "status": "skipped",
            "reason": "GEMINI_API_KEY not set",
            "model": model,
            "events": [],
            "batches": [],
        }

    if client_factory is None:
        try:
            from google import genai
        except ImportError:
            return {
                "status": "skipped",
                "reason": "google-genai package not installed (run `pip install -e .[ai]`)",
                "model": model,
                "events": [],
                "batches": [],
            }
        client = genai.Client(api_key=key)
    else:
        client = client_factory(key)

    ref_now = (now or datetime.now(ET_TZ)).astimezone(ET_TZ)
    today_str = ref_now.strftime("%Y-%m-%d")

    all_events: list[Event] = []
    batch_reports: list[dict[str, Any]] = []

    for batch_name, batch_goal in DISCOVERY_BATCHES:
        prompt = _build_batch_prompt(batch_goal, today_str)
        try:
            interaction = client.interactions.create(
                model=model,
                input=prompt,
                tools=[{"type": "google_search"}],
            )
            raw_text = getattr(interaction, "output_text", "") or ""
            items = _extract_json_array(raw_text)
            accepted = 0
            for item in items:
                cat_raw = str(item.get("category") or "general_dc").lower()
                try:
                    cat = Category(cat_raw)
                except ValueError:
                    cat = Category.GENERAL_DC

                ev_url = str(item.get("event_url") or item.get("rsvp_url") or "").strip()
                rsvp_url = str(item.get("rsvp_url") or ev_url).strip()
                if not ev_url.startswith(("http://", "https://")):
                    continue

                ev = enrich_event(
                    Event(
                        title=str(item.get("title") or ""),
                        start_time=item.get("start_time"),
                        organizer=str(item.get("organizer") or ""),
                        location=str(item.get("location") or "Washington, DC"),
                        event_url=ev_url,
                        rsvp_url=rsvp_url,
                        source_name="Gemini AI Search",
                        category=cat,
                        description=str(item.get("description") or ""),
                    ),
                    default_city="Washington, DC",
                    default_category=cat,
                    candidate_invite_urls=[u for u in (rsvp_url, ev_url) if u],
                    source_is_generic=False,
                    include_virtual=include_virtual,
                    now=ref_now,
                )
                if ev:
                    all_events.append(ev)
                    accepted += 1

            batch_reports.append({"batch": batch_name, "ok": True, "raw_items": len(items), "accepted": accepted})
        except Exception as exc:
            batch_reports.append({"batch": batch_name, "ok": False, "error": str(exc)[:200]})

    return {
        "status": "ok",
        "model": model,
        "events": all_events,
        "batches": batch_reports,
    }
