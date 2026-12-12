"""Multi-strategy scraper for DC think tanks, policy orgs, corporate & media hubs."""

from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin, urlparse

import feedparser
import httpx
from bs4 import BeautifulSoup
from icalendar import Calendar

from dc_events.classifier import enrich_event
from dc_events.models import Event, ScanResult
from dc_events.scrapers.base import (
    BaseScraper,
    extract_invite_links_from_html,
    extract_json_ld_objects,
    json_ld_to_event,
)

DATE_HINT_RE = re.compile(
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?(?:\s*(?:at|@|\||·|-)?\s*\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.))?",
    re.IGNORECASE,
)


class StructuredOrgScraper(BaseScraper):
    def scrape(self, now: datetime | None = None) -> ScanResult:
        try:
            with self._new_client() as client:
                text, status = self.fetch_text(client, self.source.url)
                events = self.parse_listing(text, base_url=self.source.url, client=client, now=now)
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

    def parse_listing(
        self,
        raw_text: str,
        *,
        base_url: str,
        client: httpx.Client | None = None,
        now: datetime | None = None,
    ) -> list[Event]:
        stripped = raw_text.lstrip()

        # 1. Direct iCal feed
        if stripped.startswith("BEGIN:VCALENDAR"):
            return self._parse_ical(raw_text, base_url=base_url, now=now)

        # 2. Direct RSS/Atom XML feed
        if stripped.startswith("<?xml") or stripped.startswith("<rss") or stripped.startswith("<feed"):
            return self._parse_rss(raw_text, base_url=base_url, now=now)

        soup = BeautifulSoup(raw_text, "lxml")

        # 3. JSON-LD Event extraction (cleanest & most resilient)
        ld_events: list[Event] = []
        for obj in extract_json_ld_objects(soup):
            ev = json_ld_to_event(
                obj,
                source=self.source,
                base_url=base_url,
                include_virtual=self.app_config.include_virtual,
                now=now,
            )
            if ev:
                ld_events.append(ev)

        if ld_events:
            return self._dedupe_local(ld_events)

        # 4. Heuristic HTML event card parsing
        card_events = self._parse_html_cards(soup, base_url=base_url, now=now)

        # 4b. Anchor-wrapped event cards (Semafor, Third Way, US Chamber, Manhattan Inst, etc.)
        if len(card_events) < 3:
            anchor_events = self._parse_anchor_event_cards(soup, base_url=base_url, now=now)
            if anchor_events:
                card_events.extend(anchor_events)

        # 5. If cards lack dates or direct RSVP links, follow a bounded set of detail pages
        if client is not None and self.app_config.max_detail_fetches_per_source > 0:
            candidate_links = self._collect_detail_links(soup, base_url=base_url, existing=card_events)
            if candidate_links and (len(card_events) < 3 or any(e.start_time is None for e in card_events)):
                detailed = self._fetch_detail_pages(
                    client,
                    candidate_links[: self.app_config.max_detail_fetches_per_source],
                    now=now,
                )
                if detailed:
                    card_events.extend(detailed)

        return self._dedupe_local(card_events)

    def _parse_ical(self, raw_text: str, *, base_url: str, now: datetime | None = None) -> list[Event]:
        events: list[Event] = []
        cal = Calendar.from_ical(raw_text)
        for comp in cal.walk("VEVENT"):
            title = str(comp.get("summary") or "").strip()
            dtstart = comp.get("dtstart")
            dtend = comp.get("dtend")
            start_val = dtstart.dt if dtstart else None
            end_val = dtend.dt if dtend else None
            if start_val and not isinstance(start_val, datetime):
                start_val = datetime(start_val.year, start_val.month, start_val.day)
            if end_val and not isinstance(end_val, datetime):
                end_val = datetime(end_val.year, end_val.month, end_val.day)

            url = str(comp.get("url") or base_url).strip()
            desc = str(comp.get("description") or "")
            loc = str(comp.get("location") or "")
            invites = extract_invite_links_from_html(desc)

            ev = enrich_event(
                Event(
                    title=title,
                    start_time=start_val,
                    end_time=end_val,
                    organizer=self.source.name,
                    location=loc,
                    event_url=url,
                    source_name=self.source.name,
                    category=self.source.category,
                    description=desc,
                ),
                default_city=self.source.default_city,
                default_category=self.source.category,
                candidate_invite_urls=invites,
                include_virtual=self.app_config.include_virtual,
                now=now,
            )
            if ev:
                events.append(ev)
        return events

    def _parse_rss(self, raw_text: str, *, base_url: str, now: datetime | None = None) -> list[Event]:
        feed = feedparser.parse(raw_text)
        events: list[Event] = []
        for entry in feed.entries[:30]:
            title = str(entry.get("title") or "").strip()
            link = str(entry.get("link") or base_url).strip()
            summary = BeautifulSoup(str(entry.get("summary") or ""), "lxml").get_text(" ", strip=True)
            date_match = DATE_HINT_RE.search(f"{title} {summary}")
            date_str = date_match.group(0) if date_match else entry.get("published")
            invites = extract_invite_links_from_html(str(entry.get("summary") or ""))

            ev = enrich_event(
                Event(
                    title=title,
                    start_time=date_str,  # type: ignore[arg-type]
                    organizer=self.source.name,
                    event_url=link,
                    source_name=self.source.name,
                    category=self.source.category,
                    description=summary,
                ),
                default_city=self.source.default_city,
                default_category=self.source.category,
                candidate_invite_urls=invites,
                include_virtual=self.app_config.include_virtual,
                now=now,
            )
            if ev:
                events.append(ev)
        return events

    def _parse_html_cards(self, soup: BeautifulSoup, *, base_url: str, now: datetime | None = None) -> list[Event]:
        events: list[Event] = []
        base_host = urlparse(base_url).netloc.lower()

        containers = soup.select(
            "article, [class*='event-card'], [class*='event-item'], [class*='event_item'], "
            "[class*='views-row'], li[class*='event'], div[class*='event-listing'] > div"
        )
        seen_urls: set[str] = set()

        for box in containers[:60]:
            heading = box.find(["h1", "h2", "h3", "h4"])
            link_tag = (heading.find("a", href=True) if heading else None) or box.find("a", href=True)
            if not link_tag:
                continue

            href = urljoin(base_url, link_tag["href"].strip())
            if href in seen_urls or not href.startswith(("http://", "https://")):
                continue

            title = (heading.get_text(" ", strip=True) if heading else link_tag.get_text(" ", strip=True)) or ""
            title = re.sub(r"\s+", " ", title).strip()
            if len(title) < 8 or title.lower() in {"events", "upcoming events", "past events", "learn more", "read more", "register"}:
                continue

            box_text = box.get_text(" ", strip=True)
            # Extract date from <time> tag first, then regex
            time_tag = box.find("time")
            date_raw = None
            if time_tag:
                date_raw = time_tag.get("datetime") or time_tag.get_text(" ", strip=True)
            if not date_raw:
                m = DATE_HINT_RE.search(box_text)
                if m:
                    date_raw = m.group(0)

            # Skip undated generic nav cards on same host unless URL clearly looks like an event detail page
            if not date_raw:
                parsed_href = urlparse(href)
                if parsed_href.netloc.lower() == base_host and not re.search(r"/event[s]?/[^/]+", parsed_href.path):
                    continue

            invites = extract_invite_links_from_html(str(box), base_url=base_url)

            ev = enrich_event(
                Event(
                    title=title,
                    start_time=date_raw,  # type: ignore[arg-type]
                    organizer=self.source.name,
                    event_url=href,
                    source_name=self.source.name,
                    category=self.source.category,
                    description=box_text[:400],
                ),
                default_city=self.source.default_city,
                default_category=self.source.category,
                candidate_invite_urls=invites,
                include_virtual=self.app_config.include_virtual,
                now=now,
            )
            if ev:
                seen_urls.add(href)
                events.append(ev)

        return events

    def _parse_anchor_event_cards(
        self,
        soup: BeautifulSoup,
        *,
        base_url: str,
        now: datetime | None = None,
    ) -> list[Event]:
        """Fallback parser for sites that wrap entire event cards in <a> tags."""
        events: list[Event] = []
        seen_urls: set[str] = set()
        skip_titles = {
            "events",
            "our events",
            "upcoming events",
            "past events",
            "event series",
            "all events",
            "learn more",
            "read more",
            "register",
            "early access",
        }

        for a in soup.find_all("a", href=True):
            href = urljoin(base_url, a["href"].strip())
            if href in seen_urls or not href.startswith(("http://", "https://")):
                continue
            lower_href = href.lower()
            if not any(
                k in lower_href
                for k in ("/event/", "/events/", "events.", "splashthat.com", "lu.ma/", "partiful.com/e/", "eventbrite.com/e/")
            ):
                continue
            if any(bad in lower_href for bad in ("/past", "/archive", "/category", "/tag", "/page/", "earlyaccess", "/our-events")):
                continue

            anchor_text = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
            if len(anchor_text) < 10:
                continue

            parent_text = re.sub(r"\s+", " ", a.parent.get_text(" ", strip=True)).strip() if a.parent else anchor_text
            context_text = anchor_text if len(anchor_text) > 30 else parent_text

            # Date extraction from <time> or regex
            time_tag = a.find("time") or (a.parent.find("time") if a.parent else None)
            date_raw = None
            if time_tag:
                date_raw = time_tag.get("datetime") or time_tag.get_text(" ", strip=True)
            if not date_raw:
                m = DATE_HINT_RE.search(context_text)
                if m:
                    date_raw = m.group(0)
            if not date_raw:
                continue

            # Extract clean title
            heading = a.find(["h1", "h2", "h3", "h4", "strong"])
            if heading:
                title = re.sub(r"\s+", " ", heading.get_text(" ", strip=True)).strip()
            else:
                title = DATE_HINT_RE.sub("", anchor_text)
                title = re.sub(r"^(?:UPCOMING|EVENT|IN-PERSON|VIRTUAL|HYBRID)\s*[:|-]?\s*", "", title, flags=re.IGNORECASE)
                title = re.sub(r"\s+", " ", title).strip(" -|·:")

            if len(title) < 8 or title.lower() in skip_titles:
                continue

            invites = extract_invite_links_from_html(str(a.parent or a), base_url=base_url)
            ev = enrich_event(
                Event(
                    title=title[:180],
                    start_time=date_raw,  # type: ignore[arg-type]
                    organizer=self.source.name,
                    event_url=href,
                    source_name=self.source.name,
                    category=self.source.category,
                    description=context_text[:400],
                ),
                default_city=self.source.default_city,
                default_category=self.source.category,
                candidate_invite_urls=invites,
                include_virtual=self.app_config.include_virtual,
                now=now,
            )
            if ev:
                seen_urls.add(href)
                events.append(ev)

        return events

    def _collect_detail_links(
        self,
        soup: BeautifulSoup,
        *,
        base_url: str,
        existing: list[Event],
    ) -> list[str]:
        base_host = urlparse(base_url).netloc.lower()
        links: list[str] = []
        seen: set[str] = set()

        for ev in existing:
            if ev.event_url and ev.event_url not in seen:
                seen.add(ev.event_url)
                links.append(ev.event_url)

        for a in soup.find_all("a", href=True):
            href = urljoin(base_url, a["href"].strip())
            parsed = urlparse(href)
            if parsed.netloc.lower() != base_host:
                continue
            if not re.search(r"/event[s]?/[a-zA-Z0-9][a-zA-Z0-9_-]{3,}", parsed.path):
                continue
            if any(bad in parsed.path.lower() for bad in ("/past", "/archive", "/category", "/tag", "/page/")):
                continue
            if href not in seen:
                seen.add(href)
                links.append(href)

        return links

    def _fetch_detail_pages(
        self,
        client: httpx.Client,
        urls: list[str],
        *,
        now: datetime | None = None,
    ) -> list[Event]:
        out: list[Event] = []
        for url in urls:
            try:
                html, _ = self.fetch_text(client, url)
            except Exception:
                continue
            soup = BeautifulSoup(html, "lxml")
            page_invites = extract_invite_links_from_html(html, base_url=url)
            ld_objs = extract_json_ld_objects(soup)
            for obj in ld_objs:
                ev = json_ld_to_event(
                    obj,
                    source=self.source,
                    base_url=url,
                    page_invite_urls=page_invites,
                    include_virtual=self.app_config.include_virtual,
                    now=now,
                )
                if ev:
                    out.append(ev)
        return out

    @staticmethod
    def _dedupe_local(events: list[Event]) -> list[Event]:
        by_key: dict[str, Event] = {}
        for ev in events:
            key = ev.canonical_url or ev.fingerprint
            prev = by_key.get(key)
            if prev is None:
                by_key[key] = ev
            else:
                if ev.invite_platform.priority > prev.invite_platform.priority and ev.rsvp_url:
                    prev.rsvp_url = ev.rsvp_url
                    prev.invite_platform = ev.invite_platform
                if prev.start_time is None and ev.start_time is not None:
                    prev.start_time = ev.start_time
                if len(ev.location) > len(prev.location):
                    prev.location = ev.location
        return list(by_key.values())
