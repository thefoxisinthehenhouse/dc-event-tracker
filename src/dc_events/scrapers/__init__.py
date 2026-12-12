"""Scraper registry and runner for DC Event Tracker."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from dc_events.config import AppConfig
from dc_events.models import ScanResult, SourceConfig
from dc_events.scrapers.eventbrite import EventbriteScraper
from dc_events.scrapers.luma import LumaScraper
from dc_events.scrapers.structured import StructuredOrgScraper


def build_scraper(source: SourceConfig, app_config: AppConfig):
    adapter = source.adapter.lower()
    if adapter == "luma":
        return LumaScraper(source, app_config)
    if adapter == "eventbrite":
        return EventbriteScraper(source, app_config)
    return StructuredOrgScraper(source, app_config)


def run_all_scrapers(
    app_config: AppConfig,
    *,
    max_workers: int = 6,
    source_filter: str | None = None,
    now: datetime | None = None,
) -> list[ScanResult]:
    sources = [s for s in app_config.sources if s.enabled]
    if source_filter:
        needle = source_filter.lower()
        sources = [s for s in sources if needle in s.name.lower() or needle in s.adapter.lower()]

    results: list[ScanResult] = []
    if not sources:
        return results

    with ThreadPoolExecutor(max_workers=min(max_workers, len(sources))) as pool:
        future_map = {
            pool.submit(build_scraper(src, app_config).scrape, now=now): src for src in sources
        }
        for fut in as_completed(future_map):
            src = future_map[fut]
            try:
                results.append(fut.result())
            except Exception as exc:  # pragma: no cover - defensive guard
                results.append(
                    ScanResult(
                        source_name=src.name,
                        adapter=src.adapter,
                        ok=False,
                        error=f"Unhandled error: {exc}",
                    )
                )

    results.sort(key=lambda r: r.source_name.lower())
    return results
