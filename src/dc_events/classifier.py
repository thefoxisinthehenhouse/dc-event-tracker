"""Normalization, DC location filtering, invite detection, and relevance scoring."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from zoneinfo import ZoneInfo

from dateutil import parser as date_parser

from dc_events.models import AttendanceMode, Category, Event, EventType, InvitePlatform

ET_TZ = ZoneInfo("America/New_York")

US_TZINFOS = {
    "EST": ZoneInfo("America/New_York"),
    "EDT": ZoneInfo("America/New_York"),
    "ET": ZoneInfo("America/New_York"),
    "CST": ZoneInfo("America/Chicago"),
    "CDT": ZoneInfo("America/Chicago"),
    "CT": ZoneInfo("America/Chicago"),
    "MST": ZoneInfo("America/Denver"),
    "MDT": ZoneInfo("America/Denver"),
    "MT": ZoneInfo("America/Denver"),
    "PST": ZoneInfo("America/Los_Angeles"),
    "PDT": ZoneInfo("America/Los_Angeles"),
    "PT": ZoneInfo("America/Los_Angeles"),
    "UTC": timezone.utc,
    "GMT": timezone.utc,
}

TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "aff",
    "ebdssbdestsearch",
    "keep_tld",
}

DC_LOCATION_PATTERNS = [
    r"\bwashington\s*,?\s*d\.?c\.?\b",
    r"\bd\.c\.\b",
    r"\bcapitol hill\b",
    r"\bk street\b",
    r"\bdupont circle\b",
    r"\bgeorgetown\b",
    r"\bnavy yard\b",
    r"\bfoggy bottom\b",
    r"\bpenn quarter\b",
    r"\bchinatown,?\s*dc\b",
    r"\bfarragut\b",
    r"\badams morgan\b",
    r"\bshaw,?\s*dc\b",
    r"\bu street\b",
    r"\bunion station\b",
    r"\bnational press club\b",
    r"\bcapitol hill club\b",
    r"\bwillard\b",
    r"\bmayflower hotel\b",
    r"\bwatergate\b",
    r"\bwalter e\.?\s*washington\b",
    r"\bstation dc\b",
    r"\barlington\s*,?\s*va\b",
    r"\balexandria\s*,?\s*va\b",
    r"\btysons\b",
    r"\bmclean\s*,?\s*va\b",
    r"\bbethesda\s*,?\s*md\b",
    r"\bnational harbor\b",
    r"\b\d{2,5}\s+[a-z0-9.\s]+(?:ave|avenue|st|street|pl|place|blvd|nw|ne|se|sw)\b.*\b(?:nw|ne|se|sw)\b",
    r"\b200\d{2}\b",
    r"\b202\d{2}\b",
    r"\b205\d{2}\b",
]

NON_DC_CITY_PATTERNS = [
    r"\bnew york(?:\s*,?\s*ny|\s+city)?\b",
    r"\bnyc\b",
    r"\bmanhattan\s*,?\s*ny\b",
    r"\bbrooklyn(?:\s*,?\s*ny)?\b",
    r"\bsan francisco\b",
    r"\blos angeles\b",
    r"\bchicago\b",
    r"\baustin(?:\s*,?\s*tx)?\b",
    r"\bdallas(?:\s*,?\s*tx)?\b",
    r"\bhouston(?:\s*,?\s*tx)?\b",
    r"\bmiami\b",
    r"\borlando\b",
    r"\btampa\b",
    r"\bpalm beach\b",
    r"\bjacksonville\b",
    r"\bboston\b",
    r"\bseattle\b",
    r"\bdenver\b",
    r"\batlanta\b",
    r"\bphiladelphia\b",
    r"\bpittsburgh\b",
    r"\bcharlotte\b",
    r"\braleigh\b",
    r"\bnashville\b",
    r"\bmemphis\b",
    r"\btennessee\b",
    r"\bsalt lake\b",
    r"\bslc\b",
    r"\bphoenix\b",
    r"\bdetroit\b",
    r"\bminneapolis\b",
    r"\bcolumbus\b",
    r"\bcleveland\b",
    r"\bcincinnati\b",
    r"\bindianapolis\b",
    r"\bkansas city\b",
    r"\bst\.?\s*louis\b",
    r"\bnew orleans\b",
    r"\blas vegas\b",
    r"\bsan diego\b",
    r"\bsan jose\b",
    r"\bpalo alto\b",
    r"\bportland\b",
    r"\bflorida\b",
    r"\btexas\b",
    r"\bcalifornia\b",
    r"\blondon\b",
    r"\bbrussels\b",
    r"\bparis\b",
    r"\bberlin\b",
    r"\bgeneva\b",
    r"\btokyo\b",
    r"\bsingapore\b",
    r"\btoronto\b",
    r"\bdubai\b",
    r"\babu dhabi\b",
    r"\briyadh\b",
    r"\bdoha\b",
    r"\bdavos\b",
    r"\bmunich\b",
    r"\bhong kong\b",
    r"\bsydney\b",
    r"\bseoul\b",
]

VIRTUAL_PATTERNS = [
    r"\bvirtual(?:ly)?\s+only\b",
    r"\bonline\s+only\b",
    r"\bwebinar\b",
    r"\bzoom\s+(?:event|meeting|webinar|link|only)\b",
    r"\blivestream\s+only\b",
    r"\bonline\s+event\b",
    r"\bvirtual\s+event\b",
]

HYBRID_PATTERNS = [
    r"\bin[- ]person\s+(?:and|&|/)\s+(?:virtual|online|livestream)\b",
    r"\b(?:virtual|online|livestream)\s+(?:and|&|/)\s+in[- ]person\b",
    r"\bhybrid\b",
]

DINNER_RECEPTION_PATTERNS = [
    r"\bdinner\b",
    r"\bgala\b",
    r"\breception\b",
    r"\bhappy\s+hour\b",
    r"\bcocktail\b",
    r"\bdrinks\b",
    r"\bales\b",
    r"\bbrews\b",
    r"\bbeer\b",
    r"\bsoir[eé]e\b",
    r"\bbanquet\b",
    r"\bluncheon\b",
    r"\bbreakfast\b",
    r"\bwine\b",
    r"\bparty\b",
    r"\bsocial\b",
    r"\bcelebration\b",
    r"\bbrunch\b",
    r"\btoast\b",
]

CONVENTION_SUMMIT_PATTERNS = [
    r"\bsummit\b",
    r"\bconvention\b",
    r"\bconference\b",
    r"\bsymposium\b",
    r"\bcongress\b",
    r"\bannual\s+meeting\b",
    r"\bforum\b",
    r"\bexpo\b",
    r"\bfestival\b",
    r"\bcpac\b",
    r"\bideas\s+festival\b",
]

NETWORKING_MIXER_PATTERNS = [
    r"\bnetworking\b",
    r"\bmixer\b",
    r"\bmeetup\b",
    r"\bsalon\b",
    r"\broundtable\b",
    r"\bcoffee\b",
    r"\bfounders\b",
    r"\byoung\s+professionals\b",
    r"\bconnect\b",
]

PANEL_BRIEFING_PATTERNS = [
    r"\bpanel\b",
    r"\bbriefing\b",
    r"\blecture\b",
    r"\bfireside\b",
    r"\bdiscussion\b",
    r"\bdebate\b",
    r"\bbook\s+(?:talk|launch|event)\b",
    r"\bkeynote\b",
    r"\bconversation\s+with\b",
    r"\bhearing\b",
    r"\bpolicy\b",
]

CONSERVATIVE_KEYWORDS = [
    "aei",
    "american enterprise institute",
    "heritage",
    "cato",
    "hudson institute",
    "federalist society",
    "fedsoc",
    "manhattan institute",
    "r street",
    "competitive enterprise",
    "cei",
    "fdd",
    "foundation for defense of democracies",
    "independent women",
    "america's future",
    "americas future",
    "capitol hill club",
    "dc gop",
    "republican",
    "conservative",
    "center-right",
    "libertarian",
    "classical liberal",
    "cpac",
    "national review",
    "the dispatch",
    "washington examiner",
    "american compass",
    "eppc",
    "hoover institution",
    "mercatus",
    "afpi",
    "america first",
    "ripon society",
    "free market",
]

MODERATE_KEYWORDS = [
    "bipartisan policy center",
    "bipartisan",
    "brookings",
    "csis",
    "atlantic council",
    "niskanen",
    "third way",
    "aspen institute",
    "moderate",
    "centrist",
    "problem solvers",
    "council on foreign relations",
    "cfr",
    "progressive policy institute",
    "wilson center",
    "carnegie endowment",
    "new america",
    "german marshall fund",
]

CORPORATE_KEYWORDS = [
    "chamber of commerce",
    "economic club",
    "business roundtable",
    "politico live",
    "punchbowl news",
    "axios live",
    "semafor",
    "the hill",
    "corporate",
    "executive",
    "ceo",
    "trade association",
    "industry",
    "finance",
    "capital markets",
    "banking",
    "energy",
    "healthcare summit",
    "manufacturing",
    "boardroom",
    "venture",
    "private equity",
    "fintech",
    "chamber",
]

TECH_POLICY_KEYWORDS = [
    "station dc",
    "defense tech",
    "ai policy",
    "tech policy",
    "ai collective",
    "govtech",
    "civic tech",
    "cybersecurity",
    "crypto policy",
    "netchoice",
    "a16z",
    "andreessen",
    "silicon valley",
    "startup",
    "founders",
    "national security tech",
    "autonomous",
    "semiconductor",
]

SPAM_NOISE_PATTERNS = [
    r"\byoga\b",
    r"\bpilates\b",
    r"\bzumba\b",
    r"\bkaraoke\b",
    r"\btarot\b",
    r"\bastrology\b",
    r"\bspeed\s+dating\b",
    r"\bsingles\s+night\b",
    r"\bpaint\s+and\s+sip\b",
    r"\bsip\s*(?:&|and)\s*shop\b",
    r"\bbar\s+crawl\b",
    r"\bclub\s+night\b",
    r"\bmorning\s+dj\b",
    r"\bcrafting\b",
    r"\bbook\s*club\b",
    r"\bvampire\b",
    r"\bhorror\b",
    r"\bkids\s+camp\b",
    r"\bstand[- ]?up\s+comedy\b",
    r"\bopen\s+mic\b",
    r"\bdrag\s+brunch\b",
    r"\brunning\s+club\b",
    r"\bsalsa\s+class\b",
    r"\bcrochet\b",
    r"\bknitting\b",
]

HIGH_SIGNAL_ORGS = {
    "american enterprise institute",
    "aei",
    "heritage",
    "cato",
    "hudson",
    "federalist society",
    "bipartisan policy center",
    "brookings",
    "csis",
    "atlantic council",
    "u.s. chamber",
    "economic club",
    "politico",
    "punchbowl",
    "axios",
    "semafor",
    "capitol hill club",
    "station dc",
    "defense tech",
    "niskanen",
    "r street",
    "manhattan institute",
    "fdd",
}


def canonicalize_url(url: str) -> str:
    if not url:
        return ""
    raw = url.strip()
    if not raw.startswith(("http://", "https://")):
        return raw
    parsed = urlparse(raw)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host == "luma.com":
        host = "lu.ma"

    kept_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_PARAMS and not k.lower().startswith("utm_")
    ]
    kept_params.sort()
    path = re.sub(r"/+$", "", parsed.path) or ""
    return urlunparse(("https", host, path, "", urlencode(kept_params), ""))


def detect_invite_platform(url: str) -> InvitePlatform:
    if not url:
        return InvitePlatform.OTHER
    host = urlparse(url.strip()).netloc.lower()
    if "partiful.com" in host:
        return InvitePlatform.PARTIFUL
    if host in {"lu.ma", "www.lu.ma", "luma.com", "www.luma.com"} or host.endswith(".lu.ma"):
        return InvitePlatform.LUMA
    if "splashthat.com" in host:
        return InvitePlatform.SPLASHTHAT
    if "rsvpify.com" in host or "paperlesspost.com" in host or "cvent.com" in host:
        return InvitePlatform.RSVPIFY
    if "eventbrite." in host:
        return InvitePlatform.EVENTBRITE
    if "meetup.com" in host:
        return InvitePlatform.MEETUP
    if host:
        return InvitePlatform.ORG_DIRECT
    return InvitePlatform.OTHER


def extract_best_invite_url(candidate_urls: list[str], fallback_url: str = "") -> tuple[str, InvitePlatform]:
    best_url = ""
    best_platform = InvitePlatform.OTHER
    best_prio = -1

    all_urls = [u for u in candidate_urls if u and u.startswith(("http://", "https://"))]
    if fallback_url:
        all_urls.append(fallback_url)

    for url in all_urls:
        plat = detect_invite_platform(url)
        prio = plat.priority
        if plat == InvitePlatform.PARTIFUL and "/e/" not in url.lower():
            prio -= 40
        if plat == InvitePlatform.EVENTBRITE and "/e/" not in url.lower():
            prio -= 35
        if prio > best_prio:
            best_prio = prio
            best_url = canonicalize_url(url)
            best_platform = plat

    return best_url or canonicalize_url(fallback_url), best_platform


def parse_datetime_et(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            dt = date_parser.parse(text, fuzzy=True, tzinfos=US_TZINFOS)
        except (ValueError, OverflowError, TypeError):
            return None

    if dt.tzinfo is None:
        return dt.replace(tzinfo=ET_TZ)
    return dt.astimezone(ET_TZ)


def make_fingerprint(title: str, start_time: datetime | None, organizer: str = "") -> str:
    norm_title = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    # Drop boilerplate words so cross-platform duplicates collide
    stop = {"the", "a", "an", "in", "dc", "washington", "event", "rsvp", "presents", "live", "2026", "2027"}
    tokens = [t for t in norm_title.split() if t not in stop][:8]
    core = "-".join(tokens) or norm_title[:40]
    date_part = start_time.strftime("%Y-%m-%d") if start_time else "nodate"
    org_part = re.sub(r"[^a-z0-9]+", "", organizer.lower())[:16]
    key = f"{core}|{date_part}|{org_part if not tokens else ''}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def classify_attendance_and_location(
    title: str,
    location: str,
    description: str,
    default_city: str = "Washington, DC",
) -> tuple[AttendanceMode, bool]:
    """Return (attendance_mode, is_dc_relevant)."""
    loc_lower = (location or "").lower()
    combined = f"{title} {location} {description}".lower()

    has_dc = any(re.search(pat, combined) for pat in DC_LOCATION_PATTERNS)
    loc_has_dc = any(re.search(pat, loc_lower) for pat in DC_LOCATION_PATTERNS)
    loc_has_non_dc = any(re.search(pat, loc_lower) for pat in NON_DC_CITY_PATTERNS)
    title_has_non_dc = any(re.search(pat, title.lower()) for pat in NON_DC_CITY_PATTERNS)

    is_hybrid = any(re.search(pat, combined) for pat in HYBRID_PATTERNS)
    is_virtual_cue = any(re.search(pat, combined) for pat in VIRTUAL_PATTERNS)

    # Explicitly in another city (and not DC)
    if (loc_has_non_dc and not loc_has_dc) or (title_has_non_dc and not has_dc):
        return AttendanceMode.IN_PERSON, False

    if is_hybrid:
        return AttendanceMode.HYBRID, (has_dc or "washington" in default_city.lower())

    if loc_has_dc:
        if is_virtual_cue and "in-person" not in combined and "in person" not in combined:
            return AttendanceMode.HYBRID, True
        return AttendanceMode.IN_PERSON, True

    if is_virtual_cue and not has_dc:
        return AttendanceMode.VIRTUAL, True

    if has_dc:
        return AttendanceMode.IN_PERSON, True

    # If no explicit location was scraped from a DC-only org calendar, treat as DC in-person
    if not loc_lower.strip() and "washington" in default_city.lower():
        return AttendanceMode.IN_PERSON, True

    # Generic venue name from a DC source (e.g., "AEI Auditorium", "Heritage Allison Auditorium")
    if loc_lower.strip() and not loc_has_non_dc and "washington" in default_city.lower():
        if any(w in loc_lower for w in ("online", "zoom", "virtual", "webinar", "livestream", "teams")):
            return AttendanceMode.VIRTUAL, True
        return AttendanceMode.IN_PERSON, True

    return AttendanceMode.UNKNOWN, False


def classify_event_type(title: str, description: str = "") -> EventType:
    text = f"{title} {description[:300]}".lower()
    if any(re.search(p, text) for p in DINNER_RECEPTION_PATTERNS):
        return EventType.DINNER_RECEPTION
    if any(re.search(p, text) for p in CONVENTION_SUMMIT_PATTERNS):
        return EventType.CONVENTION_SUMMIT
    if any(re.search(p, text) for p in NETWORKING_MIXER_PATTERNS):
        return EventType.NETWORKING_MIXER
    if any(re.search(p, text) for p in PANEL_BRIEFING_PATTERNS):
        return EventType.PANEL_BRIEFING
    return EventType.OTHER


def _keyword_match(kw: str, text: str) -> bool:
    if len(kw) <= 4 and kw.isalpha():
        return bool(re.search(rf"\b{re.escape(kw)}\b", text))
    return kw in text


def is_noise_event(title: str, description: str = "", source_is_generic: bool = False) -> bool:
    if not source_is_generic:
        return False
    # Strip internal marker tags like [Approval/Waitlist] before matching signals
    clean_desc = re.sub(r"\[[^\]]+\]", " ", description[:250])
    text = f"{title} {clean_desc}".lower()
    if any(re.search(p, text) for p in SPAM_NOISE_PATTERNS):
        return True
    # For generic marketplaces (Eventbrite / Luma DC hub), require at least one domain signal
    all_signals = (
        CONSERVATIVE_KEYWORDS
        + MODERATE_KEYWORDS
        + CORPORATE_KEYWORDS
        + TECH_POLICY_KEYWORDS
        + [
            "policy",
            "congress",
            "capitol",
            "senate",
            "house",
            "political",
            "politics",
            "government",
            "diplomacy",
            "defense",
            "national security",
            "economic",
            "economy",
            "business",
            "networking",
            "reception",
            "dinner",
            "summit",
            "conference",
            "forum",
            "gala",
            "think tank",
            "happy hour",
            "founder",
            "investor",
            "ai",
            "lobbying",
            "public affairs",
            "hill staff",
            "staffer",
            "industrial base",
            "democracy",
            "gov tech",
            "govtech",
        ]
    )
    return not any(_keyword_match(kw, text) for kw in all_signals)


def classify_category(
    title: str,
    organizer: str,
    description: str,
    default_category: Category = Category.GENERAL_DC,
) -> Category:
    text = f"{title} {organizer} {description[:400]}".lower()
    cons_hits = sum(1 for kw in CONSERVATIVE_KEYWORDS if _keyword_match(kw, text))
    mod_hits = sum(1 for kw in MODERATE_KEYWORDS if _keyword_match(kw, text))
    corp_hits = sum(1 for kw in CORPORATE_KEYWORDS if _keyword_match(kw, text))
    tech_hits = sum(1 for kw in TECH_POLICY_KEYWORDS if _keyword_match(kw, text))

    scores = [
        (cons_hits, Category.CONSERVATIVE),
        (mod_hits, Category.MODERATE),
        (corp_hits, Category.CORPORATE),
        (tech_hits, Category.TECH_POLICY),
    ]
    scores.sort(key=lambda x: x[0], reverse=True)
    if scores[0][0] > 0:
        # Preserve an explicit conservative/moderate default when keyword hits tie
        if default_category != Category.GENERAL_DC and scores[0][0] == 1:
            return default_category
        return scores[0][1]
    return default_category


def compute_relevance_score(event: Event, now: datetime | None = None) -> int:
    ref_now = now or datetime.now(ET_TZ)
    score = 50

    if event.invite_platform in {InvitePlatform.PARTIFUL, InvitePlatform.LUMA, InvitePlatform.SPLASHTHAT, InvitePlatform.RSVPIFY}:
        score += 18
    elif event.invite_platform == InvitePlatform.EVENTBRITE:
        score += 10
    elif event.invite_platform == InvitePlatform.MEETUP:
        score += 6

    type_bonus = {
        EventType.DINNER_RECEPTION: 16,
        EventType.CONVENTION_SUMMIT: 13,
        EventType.NETWORKING_MIXER: 11,
        EventType.PANEL_BRIEFING: 7,
        EventType.OTHER: 0,
    }
    score += type_bonus.get(event.event_type, 0)

    if event.attendance_mode == AttendanceMode.IN_PERSON:
        score += 10
    elif event.attendance_mode == AttendanceMode.HYBRID:
        score += 6
    elif event.attendance_mode == AttendanceMode.VIRTUAL:
        score -= 25

    if event.start_time:
        delta_days = (event.start_time.astimezone(ET_TZ) - ref_now.astimezone(ET_TZ)).total_seconds() / 86400.0
        if 0 <= delta_days <= 14:
            score += 8
        elif 14 < delta_days <= 30:
            score += 4
        elif delta_days < -0.5:
            score -= 40

    org_text = f"{event.organizer} {event.source_name}".lower()
    if any(org in org_text for org in HIGH_SIGNAL_ORGS):
        score += 5

    return max(0, min(100, score))


def enrich_event(
    event: Event,
    *,
    default_city: str = "Washington, DC",
    default_category: Category | None = None,
    candidate_invite_urls: list[str] | None = None,
    source_is_generic: bool = False,
    include_virtual: bool = False,
    now: datetime | None = None,
) -> Event | None:
    """Normalize, classify, score, and filter an Event. Returns None if filtered out."""
    event.title = re.sub(r"\s+", " ", (event.title or "")).strip()
    if len(event.title) < 4:
        return None

    event.description = re.sub(r"\s+", " ", (event.description or "")).strip()[:500]
    event.location = re.sub(r"\s+", " ", (event.location or "")).strip()[:200]
    event.organizer = re.sub(r"\s+", " ", (event.organizer or event.source_name)).strip()[:120]

    if is_noise_event(event.title, event.description, source_is_generic=source_is_generic):
        return None

    attendance, is_dc = classify_attendance_and_location(
        event.title,
        event.location,
        event.description,
        default_city=default_city,
    )
    if not is_dc:
        return None
    if attendance == AttendanceMode.VIRTUAL and not include_virtual:
        return None
    event.attendance_mode = attendance

    if not event.location and attendance in {AttendanceMode.IN_PERSON, AttendanceMode.HYBRID}:
        event.location = default_city

    urls = list(candidate_invite_urls or [])
    if event.rsvp_url:
        urls.insert(0, event.rsvp_url)
    rsvp_url, invite_platform = extract_best_invite_url(urls, fallback_url=event.event_url)
    event.event_url = canonicalize_url(event.event_url or rsvp_url)
    event.rsvp_url = rsvp_url
    event.invite_platform = invite_platform

    event.canonical_url = canonicalize_url(event.event_url or event.rsvp_url)
    if not event.canonical_url:
        return None

    event.start_time = parse_datetime_et(event.start_time)
    event.end_time = parse_datetime_et(event.end_time)

    # Filter out past events (older than 6 hours ago)
    ref_now = now or datetime.now(ET_TZ)
    if event.start_time and (event.start_time.astimezone(timezone.utc) < ref_now.astimezone(timezone.utc)):
        if (ref_now.astimezone(timezone.utc) - event.start_time.astimezone(timezone.utc)).total_seconds() > 6 * 3600:
            return None

    event.category = classify_category(
        event.title,
        event.organizer,
        event.description,
        default_category=default_category or event.category,
    )
    event.event_type = classify_event_type(event.title, event.description)
    event.fingerprint = make_fingerprint(event.title, event.start_time, event.organizer)
    event.relevance_score = compute_relevance_score(event, now=ref_now)
    return event
