"""Configuration loader for DC Event Tracker."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from dc_events.models import Category, SourceConfig


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "sources.yaml"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "events.db"
DEFAULT_DASHBOARD_PATH = PROJECT_ROOT / "index.html"
DEFAULT_DIGEST_DIR = PROJECT_ROOT / "digests"
DEFAULT_CSV_PATH = PROJECT_ROOT / "data" / "events.csv"


@dataclass
class AppConfig:
    timezone: str
    default_lookahead_days: int
    digest_lookahead_days: int
    include_virtual: bool
    max_detail_fetches_per_source: int
    request_timeout_seconds: int
    sources: list[SourceConfig]
    ai_discovery_queries: list[str]


def load_config(config_path: Path | None = None) -> AppConfig:
    path = config_path or DEFAULT_CONFIG_PATH
    with path.open("r", encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh) or {}

    settings = raw.get("settings") or {}
    sources: list[SourceConfig] = []
    for item in raw.get("sources") or []:
        cat_raw = str(item.get("category", "general_dc")).lower()
        try:
            category = Category(cat_raw)
        except ValueError:
            category = Category.GENERAL_DC
        known_keys = {"name", "adapter", "url", "category", "default_city", "enabled"}
        extra = {k: v for k, v in item.items() if k not in known_keys}
        sources.append(
            SourceConfig(
                name=str(item["name"]),
                adapter=str(item.get("adapter", "structured")),
                url=str(item["url"]),
                category=category,
                default_city=str(item.get("default_city", "Washington, DC")),
                enabled=bool(item.get("enabled", True)),
                extra=extra,
            )
        )

    return AppConfig(
        timezone=str(settings.get("timezone", "America/New_York")),
        default_lookahead_days=int(settings.get("default_lookahead_days", 30)),
        digest_lookahead_days=int(settings.get("digest_lookahead_days", 14)),
        include_virtual=bool(settings.get("include_virtual", False)),
        max_detail_fetches_per_source=int(settings.get("max_detail_fetches_per_source", 8)),
        request_timeout_seconds=int(settings.get("request_timeout_seconds", 18)),
        sources=sources,
        ai_discovery_queries=[str(q) for q in (raw.get("ai_discovery_queries") or [])],
    )
