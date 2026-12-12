"""Interactive HTML dashboard (index.html) and Markdown digest generator."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, select_autoescape

from dc_events.classifier import ET_TZ
from dc_events.models import Event, EventType, InvitePlatform


@dataclass
class DigestOutput:
    title: str
    dashboard_path: Path
    md_path: Path
    latest_md_path: Path
    csv_path: Path | None
    new_event_ids: list[int]
    new_count: int
    total_upcoming: int
    featured_invite_count: int


INVITE_BADGE_COLORS = {
    InvitePlatform.PARTIFUL: ("#7c3aed", "#f5f3ff"),
    InvitePlatform.LUMA: ("#4f46e5", "#eef2ff"),
    InvitePlatform.SPLASHTHAT: ("#0f766e", "#f0fdfa"),
    InvitePlatform.RSVPIFY: ("#0369a1", "#f0f9ff"),
    InvitePlatform.EVENTBRITE: ("#c2410c", "#fff7ed"),
    InvitePlatform.MEETUP: ("#be123c", "#fff1f2"),
    InvitePlatform.ORG_DIRECT: ("#334155", "#f1f5f9"),
    InvitePlatform.OTHER: ("#475569", "#f8fafc"),
}


DASHBOARD_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>DC Events Tracker — {{ date_label }}</title>
  <style>
    :root {
      --bg: #f1f5f9;
      --surface: #ffffff;
      --ink: #0f172a;
      --muted: #64748b;
      --border: #e2e8f0;
      --navy: #0f172a;
      --accent: #2563eb;
      --purple: #7c3aed;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, Helvetica, Arial, sans-serif;
      line-height: 1.45;
    }
    header {
      background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
      color: #fff;
      padding: 28px 20px 24px;
      border-bottom: 3px solid #3b82f6;
    }
    .container {
      max-width: 1120px;
      margin: 0 auto;
    }
    .eyebrow {
      font-size: 11px;
      letter-spacing: 1.4px;
      text-transform: uppercase;
      color: #93c5fd;
      font-weight: 700;
    }
    h1 {
      margin: 6px 0 4px;
      font-size: 28px;
      letter-spacing: -0.02em;
    }
    .subtitle {
      color: #cbd5e1;
      font-size: 14px;
      margin: 0 0 18px;
    }
    .stats {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }
    .stat-pill {
      background: rgba(255,255,255,0.09);
      border: 1px solid rgba(255,255,255,0.14);
      border-radius: 8px;
      padding: 8px 14px;
      font-size: 13px;
      color: #f8fafc;
    }
    .stat-pill strong { font-size: 16px; margin-right: 4px; }
    .stat-pill.highlight {
      background: rgba(124, 58, 237, 0.32);
      border-color: rgba(167, 139, 250, 0.45);
    }

    .controls-wrap {
      position: sticky;
      top: 0;
      z-index: 20;
      background: rgba(241, 245, 249, 0.94);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--border);
      padding: 14px 20px;
    }
    .controls-row {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      margin-bottom: 10px;
    }
    .controls-row:last-child { margin-bottom: 0; }
    .search-box {
      flex: 1 1 260px;
      padding: 9px 14px;
      border-radius: 8px;
      border: 1px solid #cbd5e1;
      font-size: 14px;
      background: #fff;
      color: var(--ink);
      outline: none;
    }
    .search-box:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(37,99,235,0.12); }
    select.sort-select {
      padding: 9px 12px;
      border-radius: 8px;
      border: 1px solid #cbd5e1;
      background: #fff;
      font-size: 13px;
      color: var(--ink);
      cursor: pointer;
    }
    .pill-group {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }
    .pill {
      border: 1px solid #cbd5e1;
      background: #fff;
      color: #334155;
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.12s ease;
    }
    .pill:hover { border-color: #94a3b8; background: #f8fafc; }
    .pill.active {
      background: var(--navy);
      color: #fff;
      border-color: var(--navy);
    }
    .pill.active-purple {
      background: var(--purple);
      color: #fff;
      border-color: var(--purple);
    }

    main {
      padding: 20px;
    }
    .results-meta {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 14px;
      font-size: 13px;
      color: var(--muted);
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
      gap: 14px;
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
      transition: transform 0.12s ease, box-shadow 0.12s ease;
    }
    .card:hover {
      transform: translateY(-1px);
      box-shadow: 0 6px 16px rgba(15, 23, 42, 0.08);
    }
    .card.social-invite {
      border-left: 4px solid var(--invite-color, #4f46e5);
    }
    .badges {
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
      margin-bottom: 8px;
    }
    .badge {
      display: inline-block;
      font-size: 11px;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 999px;
    }
    .badge-new {
      background: #dcfce7;
      color: #166534;
    }
    .badge-cat {
      background: #f8fafc;
      border: 1px solid #e2e8f0;
    }
    .badge-type {
      background: #f1f5f9;
      color: #475569;
      font-weight: 600;
    }
    .card-title {
      margin: 0 0 8px;
      font-size: 16px;
      font-weight: 700;
      line-height: 1.3;
    }
    .card-title a {
      color: var(--ink);
      text-decoration: none;
    }
    .card-title a:hover { color: var(--accent); text-decoration: underline; }
    .meta {
      font-size: 13px;
      color: #334155;
      margin-bottom: 4px;
    }
    .meta strong { color: var(--ink); }
    .location {
      font-size: 12px;
      color: var(--muted);
      margin-bottom: 8px;
    }
    .desc {
      font-size: 12.5px;
      color: #475569;
      margin: 0 0 12px;
    }
    .card-footer {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding-top: 10px;
      border-top: 1px solid #f1f5f9;
    }
    .rsvp-btn {
      display: inline-block;
      padding: 7px 13px;
      border-radius: 6px;
      font-size: 12.5px;
      font-weight: 600;
      color: #fff;
      text-decoration: none;
      background: var(--invite-color, #1d4ed8);
    }
    .rsvp-btn:hover { opacity: 0.9; }
    .src-link {
      font-size: 12px;
      color: var(--muted);
      text-decoration: none;
    }
    .src-link:hover { text-decoration: underline; }
    .empty-state {
      grid-column: 1 / -1;
      text-align: center;
      padding: 40px 20px;
      background: #fff;
      border: 1px solid var(--border);
      border-radius: 10px;
      color: var(--muted);
    }
    footer {
      padding: 20px;
      text-align: center;
      font-size: 12px;
      color: var(--muted);
    }
  </style>
</head>
<body>
  <header>
    <div class="container">
      <div class="eyebrow">Washington, D.C. Daily Briefing</div>
      <h1>DC Events Tracker</h1>
      <p class="subtitle">Updated {{ updated_display }} &bull; Moderate, Conservative, Corporate &amp; Tech/Policy Events</p>
      <div class="stats">
        <div class="stat-pill"><strong>{{ total_upcoming }}</strong> Upcoming Events</div>
        <div class="stat-pill"><strong>{{ new_count }}</strong> New Today</div>
        <div class="stat-pill highlight"><strong>{{ featured_invite_count }}</strong> Direct Invites (Partiful / Luma / Splash / Eventbrite)</div>
      </div>
    </div>
  </header>

  <div class="controls-wrap">
    <div class="container">
      <div class="controls-row">
        <input id="searchInput" class="search-box" type="search" placeholder="Search events, hosts, venues (e.g. AEI, dinner, Capitol Hill, Luma, Partiful)..." />
        <select id="sortSelect" class="sort-select" aria-label="Sort events">
          <option value="soonest">Sort: Soonest First</option>
          <option value="score">Sort: Top Picks</option>
          <option value="invites">Sort: Direct Invites First</option>
        </select>
      </div>
      <div class="controls-row">
        <div class="pill-group" id="viewFilters">
          <button class="pill active" data-view="all">All Upcoming</button>
          <button class="pill" data-view="new">New Today ({{ new_count }})</button>
          <button class="pill" data-view="invites">Direct Invites ({{ featured_invite_count }})</button>
          <button class="pill" data-view="dinners">Dinners, Receptions &amp; Happy Hours</button>
          <button class="pill" data-view="summits">Conventions &amp; Summits</button>
        </div>
      </div>
      <div class="controls-row">
        <div class="pill-group" id="catFilters">
          <button class="pill active" data-cat="all">All Affiliations</button>
          <button class="pill" data-cat="conservative">Conservative / Center-Right</button>
          <button class="pill" data-cat="moderate">Moderate / Bipartisan</button>
          <button class="pill" data-cat="corporate">Corporate / Media</button>
          <button class="pill" data-cat="tech_policy">DC Tech &amp; Defense</button>
        </div>
      </div>
    </div>
  </div>

  <main>
    <div class="container">
      <div class="results-meta">
        <span id="resultCount">Showing {{ total_upcoming }} events</span>
        <span>Bookmark this page &mdash; it refreshes automatically every morning at 8:00 AM ET</span>
      </div>
      <div id="eventGrid" class="grid"></div>
    </div>
  </main>

  <footer>
    <div class="container">
      Source scan health: {{ ok_sources }}/{{ total_sources }} direct web sources scanned cleanly.
      &bull; Updated daily via GitHub Actions &bull; Edit sources in <code>config/sources.yaml</code>
    </div>
  </footer>

  <script>
    const EVENTS = {{ events_json | safe }};

    let activeView = "all";
    let activeCat = "all";
    let searchTerm = "";
    let sortMode = "soonest";

    const grid = document.getElementById("eventGrid");
    const countEl = document.getElementById("resultCount");
    const searchInput = document.getElementById("searchInput");
    const sortSelect = document.getElementById("sortSelect");

    function esc(str) {
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function render() {
      const q = searchTerm.trim().toLowerCase();
      let filtered = EVENTS.filter(ev => {
        if (activeView === "new" && !ev.is_new) return false;
        if (activeView === "invites" && !ev.is_social_invite) return false;
        if (activeView === "dinners" && ev.event_type !== "dinner_reception" && ev.event_type !== "networking_mixer") return false;
        if (activeView === "summits" && ev.event_type !== "convention_summit") return false;
        if (activeCat !== "all" && ev.category !== activeCat) return false;
        if (q) {
          const hay = `${ev.title} ${ev.organizer} ${ev.location} ${ev.description} ${ev.invite_platform_label} ${ev.category_label}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      filtered.sort((a, b) => {
        if (sortMode === "score") {
          return (b.relevance_score - a.relevance_score) || (a.sort_ts - b.sort_ts);
        }
        if (sortMode === "invites") {
          return (b.invite_priority - a.invite_priority) || (b.relevance_score - a.relevance_score) || (a.sort_ts - b.sort_ts);
        }
        return (a.sort_ts - b.sort_ts) || (b.relevance_score - a.relevance_score);
      });

      countEl.textContent = `Showing ${filtered.length} of ${EVENTS.length} upcoming D.C. events`;

      if (!filtered.length) {
        grid.innerHTML = `<div class="empty-state">No events match your current filters. Try switching tabs or clearing the search box.</div>`;
        return;
      }

      grid.innerHTML = filtered.map(ev => {
        const desc = ev.description ? `<p class="desc">${esc(ev.description.slice(0, 190))}${ev.description.length > 190 ? "..." : ""}</p>` : "";
        const sourceLink = (ev.rsvp_url && ev.event_url && ev.rsvp_url !== ev.event_url)
          ? `<a class="src-link" href="${esc(ev.event_url)}" target="_blank" rel="noopener">Source page</a>`
          : `<span class="src-link">${esc(ev.attendance_label)}</span>`;
        return `
          <article class="card ${ev.is_social_invite ? "social-invite" : ""}" style="--invite-color:${esc(ev.invite_fg)};">
            <div>
              <div class="badges">
                ${ev.is_new ? '<span class="badge badge-new">NEW</span>' : ''}
                <span class="badge" style="background:${esc(ev.invite_bg)};color:${esc(ev.invite_fg)};">${esc(ev.invite_platform_label)}</span>
                <span class="badge badge-cat" style="color:${esc(ev.category_color)};">${esc(ev.category_label)}</span>
                <span class="badge badge-type">${esc(ev.event_type_label)}</span>
              </div>
              <h2 class="card-title"><a href="${esc(ev.primary_link)}" target="_blank" rel="noopener">${esc(ev.title)}</a></h2>
              <div class="meta"><strong>${esc(ev.date_display)}</strong> &bull; ${esc(ev.organizer)}</div>
              <div class="location">${esc(ev.location || "Washington, DC")}</div>
              ${desc}
            </div>
            <div class="card-footer">
              <a class="rsvp-btn" href="${esc(ev.primary_link)}" target="_blank" rel="noopener">Open ${esc(ev.invite_platform_label)} &rarr;</a>
              ${sourceLink}
            </div>
          </article>
        `;
      }).join("");
    }

    document.querySelectorAll("#viewFilters .pill").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#viewFilters .pill").forEach(b => b.classList.remove("active", "active-purple"));
        activeView = btn.dataset.view;
        btn.classList.add(activeView === "invites" ? "active-purple" : "active");
        render();
      });
    });

    document.querySelectorAll("#catFilters .pill").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#catFilters .pill").forEach(b => b.classList.remove("active"));
        activeCat = btn.dataset.cat;
        btn.classList.add("active");
        render();
      });
    });

    searchInput.addEventListener("input", e => {
      searchTerm = e.target.value;
      render();
    });

    sortSelect.addEventListener("change", e => {
      sortMode = e.target.value;
      render();
    });

    render();
  </script>
</body>
</html>
"""


MD_TEMPLATE = """# DC Events Digest — {{ date_label }}

**{{ new_count }} new events today** | **{{ featured_invite_count }} direct social invites** | **{{ total_upcoming }} total upcoming**

{% if featured_invites %}
## Featured Direct Invites (Partiful / Luma / Splash / Eventbrite)

{% for ev in featured_invites %}
- **[{{ ev.title }}]({{ ev.primary_link }})** (`{{ ev.invite_platform.label }}` · {{ ev.category.label }} · {{ ev.event_type.label }})
  - **When:** {{ ev.date_display }} | **Host:** {{ ev.organizer }} | **Where:** {{ ev.location or "Washington, DC" }}
{% if ev.description %}  - {{ ev.description[:200] }}{% endif %}
{% endfor %}
{% endif %}

{% for section_title, section_events in new_sections %}
## {{ section_title }} ({{ section_events|length }})

{% for ev in section_events %}
- **[{{ ev.title }}]({{ ev.primary_link }})** (`{{ ev.invite_platform.label }}` · {{ ev.category.label }})
  - **When:** {{ ev.date_display }} | **Host:** {{ ev.organizer }} | **Where:** {{ ev.location or "Washington, DC" }}
{% endfor %}

{% endfor %}
{% if not featured_invites and not new_sections %}
_No brand-new D.C. events discovered since the last run._
{% endif %}

{% if upcoming_week %}
## Coming Up in the Next 7 Days

{% for ev in upcoming_week %}
- **{{ ev.date_display }}** — [{{ ev.title }}]({{ ev.primary_link }}) ({{ ev.organizer }}, `{{ ev.invite_platform.label }}`, {{ ev.category.label }})
{% endfor %}
{% endif %}

---
_Interactive dashboard: `c:\\Event tracker\\index.html` | Source scan health: {{ ok_sources }}/{{ total_sources }} direct web sources OK._
"""


def _group_new_events(new_events: list[Event]) -> tuple[list[Event], list[tuple[str, list[Event]]]]:
    featured = [e for e in new_events if e.invite_platform.is_social_invite]
    featured.sort(
        key=lambda e: (
            -e.invite_platform.priority,
            -e.relevance_score,
            e.start_time or datetime.max.replace(tzinfo=ET_TZ),
        )
    )
    featured_ids = {e.id for e in featured if e.id is not None}

    remaining = [e for e in new_events if e.id not in featured_ids]

    dinners = [e for e in remaining if e.event_type == EventType.DINNER_RECEPTION]
    summits = [e for e in remaining if e.event_type == EventType.CONVENTION_SUMMIT]
    networking = [e for e in remaining if e.event_type == EventType.NETWORKING_MIXER]
    panels = [e for e in remaining if e.event_type in {EventType.PANEL_BRIEFING, EventType.OTHER}]

    sections: list[tuple[str, list[Event]]] = []
    for title, bucket in [
        ("New Dinners, Receptions and Happy Hours", dinners),
        ("New Conventions, Summits and Corporate Forums", summits),
        ("New Networking Mixers and Roundtables", networking),
        ("New Think Tank Panels and Policy Briefings", panels),
    ]:
        if bucket:
            bucket.sort(key=lambda e: (-e.relevance_score, e.start_time or datetime.max.replace(tzinfo=ET_TZ)))
            sections.append((title, bucket[:20]))

    return featured[:20], sections


def render_digest(
    *,
    new_events: list[Event],
    upcoming_all: list[Event],
    upcoming_week: list[Event],
    source_health: list[dict],
    dashboard_path: Path,
    digest_dir: Path,
    csv_path: Path | None = None,
    now: datetime | None = None,
) -> DigestOutput:
    ref = (now or datetime.now(ET_TZ)).astimezone(ET_TZ)
    date_slug = ref.strftime("%Y-%m-%d")
    date_label = ref.strftime("%A, %B %d, %Y")
    updated_display = ref.strftime("%a, %b %d, %Y at %I:%M %p ET").replace(" 0", " ")

    new_ids = {e.id for e in new_events if e.id is not None}

    # Combine upcoming_all with any undated new_events so nothing new is omitted from the dashboard
    by_key: dict[str, Event] = {}
    for ev in list(upcoming_all) + list(new_events):
        key = str(ev.id) if ev.id is not None else (ev.canonical_url or ev.title)
        if key not in by_key:
            by_key[key] = ev
    dashboard_events = list(by_key.values())

    events_payload: list[dict] = []
    for ev in dashboard_events:
        fg, bg = INVITE_BADGE_COLORS.get(ev.invite_platform, ("#334155", "#f1f5f9"))
        d = ev.to_dict()
        d["is_new"] = (ev.id in new_ids) if ev.id is not None else (ev.emailed_at is None)
        d["is_social_invite"] = ev.invite_platform.is_social_invite
        d["invite_priority"] = ev.invite_platform.priority
        d["invite_fg"] = fg
        d["invite_bg"] = bg
        d["category_color"] = ev.category.badge_color
        d["sort_ts"] = int(ev.start_time.timestamp()) if ev.start_time else 9_999_999_999
        events_payload.append(d)

    featured_invites, new_sections = _group_new_events(new_events)
    upcoming_week_sorted = sorted(
        upcoming_week,
        key=lambda e: (e.start_time or datetime.max.replace(tzinfo=ET_TZ), -e.relevance_score),
    )[:25]

    total_sources = len(source_health)
    ok_sources = sum(1 for s in source_health if s.get("ok"))
    total_social_invites = sum(1 for e in dashboard_events if e.invite_platform.is_social_invite)
    title = f"DC Events Tracker - {ref.strftime('%b %d, %Y')} ({len(new_events)} New)"

    # Safely escape </script> inside embedded JSON
    events_json = json.dumps(events_payload, ensure_ascii=False).replace("</", "<\\/")

    html_env = Environment(autoescape=select_autoescape(["html", "xml"]))
    html_content = html_env.from_string(DASHBOARD_TEMPLATE).render(
        date_label=date_label,
        updated_display=updated_display,
        total_upcoming=len(dashboard_events),
        new_count=len(new_events),
        featured_invite_count=total_social_invites,
        ok_sources=ok_sources,
        total_sources=total_sources,
        events_json=events_json,
    )

    md_env = Environment(autoescape=False)
    md_content = md_env.from_string(MD_TEMPLATE).render(
        date_label=date_label,
        new_count=len(new_events),
        featured_invite_count=len(featured_invites),
        total_upcoming=len(dashboard_events),
        featured_invites=featured_invites,
        new_sections=new_sections,
        upcoming_week=upcoming_week_sorted,
        ok_sources=ok_sources,
        total_sources=total_sources,
    )

    dashboard_path.parent.mkdir(parents=True, exist_ok=True)
    digest_dir.mkdir(parents=True, exist_ok=True)

    md_path = digest_dir / f"{date_slug}.md"
    latest_md_path = digest_dir / "latest.md"

    dashboard_path.write_text(html_content, encoding="utf-8")
    md_path.write_text(md_content, encoding="utf-8")
    latest_md_path.write_text(md_content, encoding="utf-8")

    return DigestOutput(
        title=title,
        dashboard_path=dashboard_path,
        md_path=md_path,
        latest_md_path=latest_md_path,
        csv_path=csv_path,
        new_event_ids=[e.id for e in new_events if e.id is not None],
        new_count=len(new_events),
        total_upcoming=len(dashboard_events),
        featured_invite_count=total_social_invites,
    )
