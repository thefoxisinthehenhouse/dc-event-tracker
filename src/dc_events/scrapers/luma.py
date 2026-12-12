"""Scraper for public Luma city pages and D.C. calendar hubs (lu.ma / luma.com)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup

from dc_events.classifier import enrich_event
from dc_events.models import Event, ScanResult
from dc_events.scrapers.base import BaseScraper, extract_json_ld_objects, json_ld_to_event


class LumaScraper(BaseScraper):
    def scrape(self, now: datetime | None = None) -> ScanResult:
        try:
            with self._new_client() as client:
                html, status = self.fetch_text(client, self.source.url)
                events = self.parse_html(html, base_url=self.source.url, now=now)
                return ScanResult(
                    source_name=self.source.name,
                    adapter=self.source.adapter,
                    events=events,
                    ok=True,
                    http_status=status,
                )
        except httpx.HTTPStatusError as exc:
            return ScanResult(
                source_name=self.source.name,
                adapter=self.source.adapter,
                ok=False,
                http_status=exc.response.status_code,
                error=f"HTTP {exc.response.status_code}",
            )
        except Exception as exc:
            return ScanResult(
                source_name=self.source.name,
                adapter=self.source.adapter,
                ok=False,
                error=str(exc)[:200],
            )

    def parse_html(self, html: str, *, base_url: str, now: datetime | None = None) -> list[Event]:
        soup = BeautifulSoup(html, "lxml")
        slug_tail = base_url.rstrip("/").rsplit("/", 1)[-1].lower()
        is_generic_hub = slug_tail in {"dc", "dctech", "washington-dc"}
        events: list[Event] = []
        seen_urls: set[str] = set()

        # 1. Extract Luma Next.js __NEXT_DATA__ event objects
        next_script = soup.find("script", id="__NEXT_DATA__")
        if next_script and (next_script.string or next_script.get_text()):
            try:
                payload = json.loads(next_script.string or next_script.get_text())
                raw_items = self._find_luma_event_dicts(payload)
                for item in raw_items:
                    ev = self._luma_dict_to_event(item, source_is_generic=is_generic_hub, now=now)
                    if ev and ev.canonical_url not in seen_urls:
                        seen_urls.add(ev.canonical_url)
                        events.append(ev)
            except json.JSONDecodeError:
                pass

        # 2. Fallback / supplement via JSON-LD Event blocks
        for obj in extract_json_ld_objects(soup):
            ev = json_ld_to_event(
                obj,
                source=self.source,
                base_url=base_url,
                source_is_generic=is_generic_hub,
                include_virtual=self.app_config.include_virtual,
                now=now,
            )
            if ev and ev.canonical_url not in seen_urls:
                seen_urls.add(ev.canonical_url)
                events.append(ev)

        return events

    def _find_luma_event_dicts(self, node: Any) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        self._walk_luma(node, found)
        return found

    def _walk_luma(self, node: Any, out: list[dict[str, Any]]) -> None:
        if isinstance(node, list):
            for item in node:
                self._walk_luma(item, out)
            return
        if not isinstance(node, dict):
            return

        # Luma wraps event metadata under {"event": {"name": ..., "start_at": ..., "url": ...}}
        if "event" in node and isinstance(node["event"], dict):
            ev_obj = node["event"]
            if ev_obj.get("name") and ev_obj.get("start_at"):
                merged = dict(ev_obj)
                if "hosts" in node and "hosts" not in merged:
                    merged["hosts"] = node["hosts"]
                if "calendar" in node and "calendar" not in merged:
                    merged["calendar"] = node["calendar"]
                out.append(merged)
                return

        if node.get("name") and node.get("start_at") and (node.get("url") or node.get("api_id")):
            out.append(node)
            return

        for val in node.values():
            if isinstance(val, (dict, list)):
                self._walk_luma(val, out)

    def _luma_dict_to_event(
        self,
        item: dict[str, Any],
        *,
        source_is_generic: bool,
        now: datetime | None = None,
    ) -> Event | None:
        title = str(item.get("name") or "").strip()
        slug = str(item.get("url") or "").strip().lstrip("/")
        if not title or not slug:
            return None

        event_url = slug if slug.startswith("http") else f"https://lu.ma/{slug}"
        geo = item.get("geo_address_info") or {}
        loc_parts = [
            str(geo.get("address") or "").strip(),
            str(geo.get("city_state") or geo.get("city") or "").strip(),
        ]
        location = ", ".join(p for p in loc_parts if p) or str(geo.get("full_address") or "").strip()
        if item.get("location_type") == "online" and not location:
            location = "Online / Virtual"

        organizer = self.source.name
        hosts = item.get("hosts")
        if isinstance(hosts, list) and hosts and isinstance(hosts[0], dict) and hosts[0].get("name"):
            organizer = str(hosts[0]["name"]).strip()
        elif isinstance(item.get("calendar"), dict) and item["calendar"].get("name"):
            organizer = str(item["calendar"]["name"]).strip()

        desc = str(item.get("description") or "").strip()
        if item.get("waitlist_enabled") or item.get("require_approval"):
            desc = f"[Approval/Waitlist] {desc}".strip()

        raw_event = Event(
            title=title,
            start_time=item.get("start_at"),  # type: ignore[arg-type]
            end_time=item.get("end_at"),  # type: ignore[arg-type]
            organizer=organizer,
            location=location,
            event_url=event_url,
            rsvp_url=event_url,
            source_name=self.source.name,
            category=self.source.category,
            description=desc,
        )
        return enrich_event(
            raw_event,
            default_city=self.source.default_city,
            default_category=self.source.category,
            candidate_invite_urls=[event_url],
            source_is_generic=source_is_generic,
            include_virtual=self.app_config.include_virtual,
            now=now,
        )
