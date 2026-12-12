"""Scraper for Eventbrite Washington, D.C. public listings."""

from __future__ import annotations

from datetime import datetime

import httpx
from bs4 import BeautifulSoup

from dc_events.models import Event, ScanResult
from dc_events.scrapers.base import BaseScraper, extract_json_ld_objects, json_ld_to_event


class EventbriteScraper(BaseScraper):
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
        events: list[Event] = []
        seen: set[str] = set()

        for obj in extract_json_ld_objects(soup):
            ev = json_ld_to_event(
                obj,
                source=self.source,
                base_url=base_url,
                source_is_generic=True,
                include_virtual=self.app_config.include_virtual,
                now=now,
            )
            if ev and ev.canonical_url not in seen:
                seen.add(ev.canonical_url)
                events.append(ev)

        return events
