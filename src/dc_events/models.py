"""Typed data models and enums for DC Event Tracker."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Category(str, Enum):
    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    CORPORATE = "corporate"
    TECH_POLICY = "tech_policy"
    GENERAL_DC = "general_dc"

    @property
    def label(self) -> str:
        return {
            Category.CONSERVATIVE: "Conservative / Center-Right",
            Category.MODERATE: "Moderate / Bipartisan",
            Category.CORPORATE: "Corporate / Media",
            Category.TECH_POLICY: "DC Tech & Defense Policy",
            Category.GENERAL_DC: "DC Policy & Networking",
        }[self]

    @property
    def badge_color(self) -> str:
        return {
            Category.CONSERVATIVE: "#b91c1c",
            Category.MODERATE: "#1d4ed8",
            Category.CORPORATE: "#0f766e",
            Category.TECH_POLICY: "#6d28d9",
            Category.GENERAL_DC: "#475569",
        }[self]


class EventType(str, Enum):
    DINNER_RECEPTION = "dinner_reception"
    CONVENTION_SUMMIT = "convention_summit"
    NETWORKING_MIXER = "networking_mixer"
    PANEL_BRIEFING = "panel_briefing"
    OTHER = "other"

    @property
    def label(self) -> str:
        return {
            EventType.DINNER_RECEPTION: "Dinner / Reception / Happy Hour",
            EventType.CONVENTION_SUMMIT: "Convention / Summit",
            EventType.NETWORKING_MIXER: "Networking / Mixer",
            EventType.PANEL_BRIEFING: "Panel / Policy Briefing",
            EventType.OTHER: "Event",
        }[self]


class InvitePlatform(str, Enum):
    PARTIFUL = "partiful"
    LUMA = "luma"
    SPLASHTHAT = "splashthat"
    RSVPIFY = "rsvpify"
    EVENTBRITE = "eventbrite"
    MEETUP = "meetup"
    ORG_DIRECT = "org_direct"
    OTHER = "other"

    @property
    def label(self) -> str:
        return {
            InvitePlatform.PARTIFUL: "Partiful",
            InvitePlatform.LUMA: "Luma",
            InvitePlatform.SPLASHTHAT: "SplashThat",
            InvitePlatform.RSVPIFY: "RSVPify",
            InvitePlatform.EVENTBRITE: "Eventbrite",
            InvitePlatform.MEETUP: "Meetup",
            InvitePlatform.ORG_DIRECT: "Org RSVP",
            InvitePlatform.OTHER: "RSVP",
        }[self]

    @property
    def priority(self) -> int:
        return {
            InvitePlatform.PARTIFUL: 100,
            InvitePlatform.LUMA: 90,
            InvitePlatform.SPLASHTHAT: 80,
            InvitePlatform.RSVPIFY: 75,
            InvitePlatform.EVENTBRITE: 70,
            InvitePlatform.MEETUP: 60,
            InvitePlatform.ORG_DIRECT: 40,
            InvitePlatform.OTHER: 20,
        }[self]

    @property
    def is_social_invite(self) -> bool:
        return self in {
            InvitePlatform.PARTIFUL,
            InvitePlatform.LUMA,
            InvitePlatform.SPLASHTHAT,
            InvitePlatform.RSVPIFY,
            InvitePlatform.EVENTBRITE,
            InvitePlatform.MEETUP,
        }


class AttendanceMode(str, Enum):
    IN_PERSON = "in_person"
    HYBRID = "hybrid"
    VIRTUAL = "virtual"
    UNKNOWN = "unknown"

    @property
    def label(self) -> str:
        return {
            AttendanceMode.IN_PERSON: "In-Person DC",
            AttendanceMode.HYBRID: "Hybrid (DC + Online)",
            AttendanceMode.VIRTUAL: "Virtual",
            AttendanceMode.UNKNOWN: "Location TBD",
        }[self]


@dataclass
class SourceConfig:
    name: str
    adapter: str
    url: str
    category: Category = Category.GENERAL_DC
    default_city: str = "Washington, DC"
    enabled: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Event:
    title: str
    start_time: datetime | None
    event_url: str
    source_name: str
    organizer: str = ""
    end_time: datetime | None = None
    location: str = ""
    rsvp_url: str = ""
    invite_platform: InvitePlatform = InvitePlatform.ORG_DIRECT
    category: Category = Category.GENERAL_DC
    event_type: EventType = EventType.OTHER
    attendance_mode: AttendanceMode = AttendanceMode.UNKNOWN
    description: str = ""
    relevance_score: int = 50
    canonical_url: str = ""
    fingerprint: str = ""
    id: int | None = None
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    emailed_at: datetime | None = None
    extra_sources: list[str] = field(default_factory=list)

    @property
    def primary_link(self) -> str:
        return self.rsvp_url or self.event_url

    @property
    def date_display(self) -> str:
        if not self.start_time:
            return "Date TBD"
        # Format cleanly across Windows/POSIX without %-I issues
        day_str = self.start_time.strftime("%a, %b %d")
        hour = self.start_time.strftime("%I").lstrip("0") or "12"
        minute = self.start_time.strftime("%M")
        ampm = self.start_time.strftime("%p")
        if self.start_time.hour == 0 and self.start_time.minute == 0:
            return day_str
        return f"{day_str} · {hour}:{minute} {ampm} ET"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "date_display": self.date_display,
            "organizer": self.organizer,
            "location": self.location,
            "event_url": self.event_url,
            "rsvp_url": self.rsvp_url,
            "primary_link": self.primary_link,
            "invite_platform": self.invite_platform.value,
            "invite_platform_label": self.invite_platform.label,
            "category": self.category.value,
            "category_label": self.category.label,
            "event_type": self.event_type.value,
            "event_type_label": self.event_type.label,
            "attendance_mode": self.attendance_mode.value,
            "attendance_label": self.attendance_mode.label,
            "source_name": self.source_name,
            "description": self.description,
            "relevance_score": self.relevance_score,
            "canonical_url": self.canonical_url,
            "fingerprint": self.fingerprint,
            "first_seen_at": self.first_seen_at.isoformat() if self.first_seen_at else None,
            "last_seen_at": self.last_seen_at.isoformat() if self.last_seen_at else None,
            "emailed_at": self.emailed_at.isoformat() if self.emailed_at else None,
            "extra_sources": self.extra_sources,
        }


@dataclass
class ScanResult:
    source_name: str
    adapter: str
    events: list[Event] = field(default_factory=list)
    ok: bool = True
    error: str = ""
    http_status: int | None = None
