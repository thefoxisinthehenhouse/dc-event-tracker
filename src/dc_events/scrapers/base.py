"""Shared HTTP, JSON-LD, and invite-link extraction helpers for scrapers."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from dc_events.classifier import enrich_event
from dc_events.config import AppConfig
from dc_events.models import Event, ScanResult, SourceConfig

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

SOCIAL_INVITE_URL_RE = re.compile(
    r"https?://(?:www\.|go\.)?"
    r"(?:partiful\.com/e/[^\s\"'<>)]+|"
    r"(?:lu\.ma|luma\.com)/[a-zA-Z0-9_-]{4,}|"
    r"[a-zA-Z0-9-]+\.splashthat\.com[^\s\"'<>)]*|"
    r"eventbrite\.com/e/[^\s\"'<>)]+|"
    r"[a-zA-Z0-9-]+\.rsvpify\.com[^\s\"'<>)]*|"
    r"meetup\.com/[^/\s\"'<>)]+/events/\d+[^\s\"'<>)]*)",
    re.IGNORECASE,
)


def extract_invite_links_from_html(html: str, base_url: str = "") -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for match in SOCIAL_INVITE_URL_RE.findall(html or ""):
        cleaned = match.rstrip(".,;:)")
        if cleaned not in seen:
            seen.add(cleaned)
            found.append(cleaned)

    if base_url and html:
        soup = BeautifulSoup(html, "lxml")
        for a in soup.find_all("a", href=True):
            href = urljoin(base_url, a["href"].strip())
            text = (a.get_text(" ", strip=True) or "").lower()
            if SOCIAL_INVITE_URL_RE.match(href) and href not in seen:
                seen.add(href)
                found.append(href)
            elif any(w in text for w in ("rsvp", "register", "tickets", "attend", "sign up")) and href.startswith("http"):
                if href not in seen and "mailto:" not in href:
                    seen.add(href)
                    found.append(href)
    return found


def extract_json_ld_objects(soup: BeautifulSoup) -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    for script in soup.find_all("script", type=lambda t: t and "ld+json" in t.lower()):
        raw = script.string or script.get_text() or ""
        raw = raw.strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        _flatten_json_ld(parsed, objects)
    return objects


def _flatten_json_ld(node: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(node, list):
        for item in node:
            _flatten_json_ld(item, out)
        return
    if not isinstance(node, dict):
        return

    node_type = node.get("@type")
    types = [node_type] if isinstance(node_type, str) else (node_type or [])
    lower_types = {str(t).lower() for t in types}

    if any(t in lower_types for t in ("event", "socialevent", "businessevent", "educationevent", "eventseries")):
        out.append(node)

    if "@graph" in node:
        _flatten_json_ld(node["@graph"], out)
    if "itemListElement" in node:
        for elem in node["itemListElement"] if isinstance(node["itemListElement"], list) else []:
            if isinstance(elem, dict):
                _flatten_json_ld(elem.get("item", elem), out)
    if "subEvent" in node:
        _flatten_json_ld(node["subEvent"], out)


def json_ld_to_event(
    obj: dict[str, Any],
    *,
    source: SourceConfig,
    base_url: str,
    page_invite_urls: list[str] | None = None,
    source_is_generic: bool = False,
    include_virtual: bool = False,
    now: datetime | None = None,
) -> Event | None:
    title = str(obj.get("name") or "").strip()
    if not title:
        return None

    url = str(obj.get("url") or base_url).strip()
    if url and not url.startswith(("http://", "https://")):
        url = urljoin(base_url, url)

    location_str = _parse_json_ld_location(obj.get("location"))
    attendance_hint = str(obj.get("eventAttendanceMode") or "").lower()
    if "online" in attendance_hint and "mixed" not in attendance_hint and not location_str:
        location_str = "Virtual / Online"
    elif "mixed" in attendance_hint:
        location_str = f"{location_str} (Hybrid)".strip()

    organizer_str = _parse_json_ld_organizer(obj.get("organizer")) or source.name
    description = BeautifulSoup(str(obj.get("description") or ""), "lxml").get_text(" ", strip=True)

    candidate_urls = list(page_invite_urls or [])
    offers = obj.get("offers")
    if isinstance(offers, dict) and offers.get("url"):
        candidate_urls.insert(0, str(offers["url"]))
    elif isinstance(offers, list):
        for off in offers:
            if isinstance(off, dict) and off.get("url"):
                candidate_urls.insert(0, str(off["url"]))

    raw_event = Event(
        title=title,
        start_time=obj.get("startDate"),  # type: ignore[arg-type]
        end_time=obj.get("endDate"),  # type: ignore[arg-type]
        organizer=organizer_str,
        location=location_str,
        event_url=url,
        source_name=source.name,
        category=source.category,
        description=description,
    )
    return enrich_event(
        raw_event,
        default_city=source.default_city,
        default_category=source.category,
        candidate_invite_urls=candidate_urls,
        source_is_generic=source_is_generic,
        include_virtual=include_virtual,
        now=now,
    )


def _parse_json_ld_location(loc: Any) -> str:
    if isinstance(loc, list):
        parts = [_parse_json_ld_location(item) for item in loc]
        return " / ".join(p for p in parts if p)
    if isinstance(loc, str):
        return loc.strip()
    if not isinstance(loc, dict):
        return ""
    loc_type = str(loc.get("@type") or "").lower()
    if "virtual" in loc_type:
        return "Online / Virtual"
    name = str(loc.get("name") or "").strip()
    addr = loc.get("address")
    addr_parts: list[str] = []
    if isinstance(addr, str):
        addr_parts.append(addr.strip())
    elif isinstance(addr, dict):
        for key in ("streetAddress", "addressLocality", "addressRegion", "postalCode"):
            val = str(addr.get(key) or "").strip()
            if val:
                addr_parts.append(val)
    addr_str = ", ".join(addr_parts)
    if name and addr_str and name.lower() not in addr_str.lower():
        return f"{name}, {addr_str}"
    return addr_str or name


def _parse_json_ld_organizer(org: Any) -> str:
    if isinstance(org, str):
        return org.strip()
    if isinstance(org, list) and org:
        return _parse_json_ld_organizer(org[0])
    if isinstance(org, dict):
        return str(org.get("name") or "").strip()
    return ""


class BaseScraper:
    def __init__(self, source: SourceConfig, app_config: AppConfig):
        self.source = source
        self.app_config = app_config

    def _new_client(self) -> httpx.Client:
        return httpx.Client(
            headers=DEFAULT_HEADERS,
            timeout=httpx.Timeout(self.app_config.request_timeout_seconds),
            follow_redirects=True,
        )

    def fetch_text(self, client: httpx.Client, url: str) -> tuple[str, int]:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.text, resp.status_code

    def scrape(self, now: datetime | None = None) -> ScanResult:  # pragma: no cover - abstract
        raise NotImplementedError
