"""Interactive HTML dashboard (index.html) and Markdown digest generator."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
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
      --gold: #d97706;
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
      padding: 26px 20px 22px;
      border-bottom: 3px solid #3b82f6;
    }
    .container {
      max-width: 1140px;
      margin: 0 auto;
    }
    .header-top {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: flex-start;
      gap: 12px;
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
      margin: 0 0 16px;
    }
    .export-links {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
    .export-link {
      font-size: 12px;
      font-weight: 600;
      color: #e2e8f0;
      text-decoration: none;
      padding: 6px 11px;
      border-radius: 6px;
      background: rgba(255,255,255,0.08);
      border: 1px solid rgba(255,255,255,0.16);
    }
    .export-link:hover { background: rgba(255,255,255,0.16); color: #fff; }
    .stats {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }
    .stat-pill {
      background: rgba(255,255,255,0.09);
      border: 1px solid rgba(255,255,255,0.14);
      border-radius: 8px;
      padding: 7px 13px;
      font-size: 13px;
      color: #f8fafc;
    }
    .stat-pill strong { font-size: 16px; margin-right: 4px; }
    .stat-pill.highlight {
      background: rgba(124, 58, 237, 0.32);
      border-color: rgba(167, 139, 250, 0.45);
    }

    .controls-wrap {
      position: static;
      background: rgba(241, 245, 249, 0.96);
      border-bottom: 1px solid var(--border);
      padding: 12px 20px;
    }
    @media (min-width: 900px) and (min-height: 720px) {
      .controls-wrap {
        position: sticky;
        top: 0;
        z-index: 20;
        backdrop-filter: blur(8px);
      }
    }
    .controls-row {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      margin-bottom: 9px;
    }
    .controls-row:last-child { margin-bottom: 0; }
    .filter-toggle-btn {
      display: none;
      align-items: center;
      gap: 6px;
      padding: 8px 12px;
      border-radius: 8px;
      border: 1px solid #cbd5e1;
      background: #fff;
      color: var(--ink);
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
    }
    .filter-toggle-btn.has-filters {
      border-color: var(--accent);
      color: var(--accent);
      background: #eff6ff;
    }
    .collapsible-filters {
      display: block;
    }
    .back-to-top {
      position: fixed;
      right: 16px;
      bottom: 18px;
      z-index: 30;
      border: 1px solid rgba(255,255,255,0.18);
      background: rgba(15, 23, 42, 0.9);
      color: #fff;
      padding: 9px 14px;
      border-radius: 999px;
      font-size: 12.5px;
      font-weight: 700;
      cursor: pointer;
      box-shadow: 0 6px 18px rgba(15, 23, 42, 0.25);
      display: none;
    }
    .back-to-top.visible { display: inline-flex; align-items: center; gap: 5px; }
    @media (max-width: 768px) {
      header { padding: 16px 14px 14px; }
      h1 { font-size: 22px; margin: 4px 0 2px; }
      .subtitle { font-size: 12.5px; margin-bottom: 10px; }
      .stats { gap: 6px; }
      .stat-pill { padding: 5px 9px; font-size: 12px; }
      .stat-pill strong { font-size: 13.5px; }
      .controls-wrap { padding: 10px 14px; }
      .controls-row { margin-bottom: 8px; }
      .search-box { flex: 1 1 160px; font-size: 15px; }
      .filter-toggle-btn { display: inline-flex; }
      .collapsible-filters { display: none; padding-top: 4px; }
      .collapsible-filters.open { display: block; }
      .pill-group {
        flex-wrap: nowrap;
        overflow-x: auto;
        -webkit-overflow-scrolling: touch;
        scrollbar-width: none;
        width: 100%;
        padding-bottom: 2px;
      }
      .pill-group::-webkit-scrollbar { display: none; }
      .pill { flex-shrink: 0; }
      .pill-sep { display: none; }
      main { padding: 14px 14px 28px; }
      .grid { grid-template-columns: 1fr; gap: 12px; }
      .export-links { width: 100%; }
    }
    .search-box {
      flex: 1 1 250px;
      padding: 8px 13px;
      border-radius: 8px;
      border: 1px solid #cbd5e1;
      font-size: 14px;
      background: #fff;
      color: var(--ink);
      outline: none;
    }
    .search-box:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(37,99,235,0.12); }
    select.sort-select {
      padding: 8px 11px;
      border-radius: 8px;
      border: 1px solid #cbd5e1;
      background: #fff;
      font-size: 13px;
      color: var(--ink);
      cursor: pointer;
    }
    .layout-toggle {
      display: inline-flex;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      overflow: hidden;
      background: #fff;
    }
    .layout-btn {
      border: 0;
      background: transparent;
      padding: 8px 12px;
      font-size: 12.5px;
      font-weight: 600;
      color: #475569;
      cursor: pointer;
    }
    .layout-btn.active {
      background: var(--navy);
      color: #fff;
    }
    .pill-group {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }
    .pill {
      border: 1px solid #cbd5e1;
      background: #fff;
      color: #334155;
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.12s ease;
    }
    .pill:hover { border-color: #94a3b8; background: #f8fafc; }
    .pill.active { background: var(--navy); color: #fff; border-color: var(--navy); }
    .pill.active-purple { background: var(--purple); color: #fff; border-color: var(--purple); }
    .pill.active-gold { background: var(--gold); color: #fff; border-color: var(--gold); }
    .pill-sep {
      width: 1px;
      height: 18px;
      background: #cbd5e1;
      margin: 0 4px;
    }

    main { padding: 18px 20px 28px; }
    .results-meta {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 14px;
      font-size: 13px;
      color: var(--muted);
    }
    .hidden-toggle {
      background: none;
      border: none;
      color: var(--accent);
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
      padding: 0;
    }
    .hidden-toggle:hover { text-decoration: underline; }

    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(335px, 1fr));
      gap: 14px;
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 15px;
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
    .card.social-invite { border-left: 4px solid var(--invite-color, #4f46e5); }
    .card.is-starred { box-shadow: 0 0 0 2px rgba(217, 119, 6, 0.35); }
    .card.is-hidden { opacity: 0.55; }

    .card-top-row {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 6px;
      margin-bottom: 8px;
    }
    .badges {
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
    }
    .badge {
      display: inline-block;
      font-size: 11px;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 999px;
    }
    .badge-new { background: #dcfce7; color: #166534; }
    .badge-cat { background: #f8fafc; border: 1px solid #e2e8f0; }
    .badge-type { background: #f1f5f9; color: #475569; font-weight: 600; }

    .triage-btns {
      display: flex;
      gap: 4px;
      flex-shrink: 0;
    }
    .icon-btn {
      border: 1px solid #e2e8f0;
      background: #fff;
      color: #64748b;
      width: 28px;
      height: 28px;
      border-radius: 6px;
      cursor: pointer;
      font-size: 14px;
      line-height: 1;
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }
    .icon-btn:hover { background: #f8fafc; color: #0f172a; border-color: #cbd5e1; }
    .icon-btn.starred { color: #d97706; background: #fffbeb; border-color: #fcd34d; }

    .card-title {
      margin: 0 0 7px;
      font-size: 16px;
      font-weight: 700;
      line-height: 1.3;
    }
    .card-title a { color: var(--ink); text-decoration: none; }
    .card-title a:hover { color: var(--accent); text-decoration: underline; }
    .meta { font-size: 13px; color: #334155; margin-bottom: 3px; }
    .meta strong { color: var(--ink); }
    .location { font-size: 12px; color: var(--muted); margin-bottom: 8px; }
    .desc { font-size: 12.5px; color: #475569; margin: 0 0 12px; }

    .card-footer {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding-top: 10px;
      border-top: 1px solid #f1f5f9;
    }
    .btn-row {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }
    .rsvp-btn {
      display: inline-block;
      padding: 6px 12px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 600;
      color: #fff;
      text-decoration: none;
      background: var(--invite-color, #1d4ed8);
    }
    .rsvp-btn:hover { opacity: 0.92; }
    .cal-btn {
      display: inline-block;
      padding: 5px 9px;
      border-radius: 6px;
      font-size: 11.5px;
      font-weight: 600;
      color: #334155;
      background: #f8fafc;
      border: 1px solid #cbd5e1;
      text-decoration: none;
      cursor: pointer;
    }
    .cal-btn:hover { background: #e2e8f0; color: #0f172a; }
    .src-link { font-size: 11.5px; color: var(--muted); text-decoration: none; }
    .src-link:hover { text-decoration: underline; }

    /* Agenda view */
    .agenda-list { display: flex; flex-direction: column; gap: 18px; }
    .agenda-day {
      background: #fff;
      border: 1px solid var(--border);
      border-radius: 10px;
      overflow: hidden;
    }
    .agenda-day-header {
      background: #f8fafc;
      border-bottom: 1px solid var(--border);
      padding: 10px 16px;
      font-size: 14px;
      font-weight: 700;
      color: #0f172a;
      display: flex;
      justify-content: space-between;
    }
    .agenda-row {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      padding: 12px 16px;
      border-bottom: 1px solid #f1f5f9;
    }
    .agenda-row:last-child { border-bottom: 0; }
    .agenda-row.is-hidden { opacity: 0.55; }
    .agenda-main { flex: 1 1 360px; min-width: 0; }
    .agenda-time {
      font-size: 12px;
      font-weight: 700;
      color: #475569;
      margin-bottom: 3px;
    }
    .agenda-title {
      font-size: 15px;
      font-weight: 700;
      margin: 2px 0;
    }
    .agenda-title a { color: var(--ink); text-decoration: none; }
    .agenda-title a:hover { color: var(--accent); text-decoration: underline; }
    .agenda-sub { font-size: 12px; color: var(--muted); }
    .agenda-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }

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
      padding: 18px 20px 28px;
      text-align: center;
      font-size: 12px;
      color: var(--muted);
    }
  </style>
</head>
<body>
  <header>
    <div class="container">
      <div class="header-top">
        <div>
          <div class="eyebrow">Washington, D.C. Daily Briefing</div>
          <h1>DC Events Tracker</h1>
          <p class="subtitle">Updated {{ updated_display }} &bull; Moderate, Conservative, Corporate &amp; Tech/Policy Events</p>
        </div>
        <div class="export-links">
          <a class="export-link" href="events.csv" download>Download CSV</a>
          <a class="export-link" href="latest.md" target="_blank" rel="noopener">Markdown Digest</a>
        </div>
      </div>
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
        <input id="searchInput" class="search-box" type="search" placeholder="Search events, hosts, venues..." />
        <button id="filterToggleBtn" class="filter-toggle-btn" type="button" aria-expanded="false" aria-controls="collapsibleFilters">Filters</button>
        <div class="layout-toggle" role="group" aria-label="Layout view">
          <button class="layout-btn active" data-layout="grid">Cards</button>
          <button class="layout-btn" data-layout="agenda">Agenda</button>
        </div>
      </div>
      <div id="collapsibleFilters" class="collapsible-filters">
        <div class="controls-row">
          <select id="sortSelect" class="sort-select" aria-label="Sort events">
            <option value="soonest">Sort: Soonest First</option>
            <option value="score">Sort: Top Picks</option>
            <option value="invites">Sort: Direct Invites First</option>
          </select>
          <div class="pill-group" id="viewFilters">
            <button class="pill active" data-view="all">All Upcoming</button>
            <button class="pill" data-view="new">New Today ({{ new_count }})</button>
            <button class="pill" data-view="invites">Direct Invites ({{ featured_invite_count }})</button>
            <button class="pill" data-view="dinners">Dinners &amp; Receptions</button>
            <button class="pill" data-view="summits">Conventions &amp; Summits</button>
            <button class="pill" data-view="saved" id="savedPill">&#9733; Saved (0)</button>
          </div>
        </div>
        <div class="controls-row">
          <div class="pill-group" id="dateFilters">
            <button class="pill active" data-days="all">Any Date</button>
            <button class="pill" data-days="7">This Week (7d)</button>
            <button class="pill" data-days="14">Next 14 Days</button>
            <button class="pill" data-days="30">Next 30 Days</button>
          </div>
          <span class="pill-sep"></span>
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
  </div>

  <main>
    <div class="container">
      <div class="results-meta">
        <span id="resultCount">Showing {{ total_upcoming }} events</span>
        <div>
          <button id="toggleHiddenBtn" class="hidden-toggle" style="display:none;"></button>
          <span style="margin-left:10px;">Refreshes daily at 8:00 AM ET</span>
        </div>
      </div>
      <div id="eventContainer"></div>
    </div>
  </main>

  <button id="backToTopBtn" class="back-to-top" type="button" aria-label="Back to top">&uarr; Top</button>

  <footer>
    <div class="container">
      Source scan health: {{ ok_sources }}/{{ total_sources }} direct web sources scanned cleanly.
      &bull; Updated daily via GitHub Actions &bull; Edit sources in <code>config/sources.yaml</code>
    </div>
  </footer>

  <script>
    const EVENTS = {{ events_json | safe }};
    const GENERATED_TS = {{ generated_ts }};
    const STARRED_KEY = "dc_events_starred_v1";
    const HIDDEN_KEY = "dc_events_hidden_v1";

    function loadSet(key) {
      try { return new Set(JSON.parse(localStorage.getItem(key) || "[]")); }
      catch { return new Set(); }
    }
    function saveSet(key, setObj) {
      try { localStorage.setItem(key, JSON.stringify([...setObj])); } catch {}
    }

    const starredSet = loadSet(STARRED_KEY);
    const hiddenSet = loadSet(HIDDEN_KEY);

    let activeView = "all";
    let activeCat = "all";
    let activeDays = "all";
    let searchTerm = "";
    let sortMode = "soonest";
    let layoutMode = "grid";
    let showHidden = false;

    const container = document.getElementById("eventContainer");
    const countEl = document.getElementById("resultCount");
    const searchInput = document.getElementById("searchInput");
    const sortSelect = document.getElementById("sortSelect");
    const savedPill = document.getElementById("savedPill");
    const toggleHiddenBtn = document.getElementById("toggleHiddenBtn");
    const filterToggleBtn = document.getElementById("filterToggleBtn");
    const collapsibleFilters = document.getElementById("collapsibleFilters");
    const backToTopBtn = document.getElementById("backToTopBtn");

    function updateFilterBadge() {
      let activeCount = 0;
      if (activeView !== "all") activeCount++;
      if (activeCat !== "all") activeCount++;
      if (activeDays !== "all") activeCount++;
      if (sortMode !== "soonest") activeCount++;
      const isOpen = collapsibleFilters.classList.contains("open");
      filterToggleBtn.textContent = activeCount > 0 ? `Filters (${activeCount})` : (isOpen ? "Hide Filters" : "Filters");
      filterToggleBtn.classList.toggle("has-filters", activeCount > 0);
      filterToggleBtn.setAttribute("aria-expanded", String(isOpen));
    }

    function esc(str) {
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function eventKey(ev) {
      return ev.fingerprint || ev.canonical_url || String(ev.id);
    }

    function buildGCalUrl(ev) {
      if (!ev.gcal_start) return "";
      const params = new URLSearchParams({
        action: "TEMPLATE",
        text: ev.title,
        dates: `${ev.gcal_start}/${ev.gcal_end}`,
        location: ev.location || "Washington, DC",
        details: `${ev.organizer ? "Host: " + ev.organizer + "\n" : ""}RSVP / Invite: ${ev.primary_link}\n\n${ev.description || ""}`
      });
      return `https://calendar.google.com/calendar/render?${params.toString()}`;
    }

    function downloadIcs(key) {
      const ev = EVENTS.find(e => eventKey(e) === key);
      if (!ev || !ev.gcal_start) return;
      const escIcs = s => String(s || "").replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/,/g, "\\,").replace(/;/g, "\\;");
      const lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//DC Events Tracker//EN",
        "BEGIN:VEVENT",
        `UID:${escIcs(key)}@dc-events-tracker`,
        `DTSTART:${ev.gcal_start}`,
        `DTEND:${ev.gcal_end}`,
        `SUMMARY:${escIcs(ev.title)}`,
        `LOCATION:${escIcs(ev.location || "Washington, DC")}`,
        `DESCRIPTION:${escIcs((ev.organizer ? "Host: " + ev.organizer + "\n" : "") + "RSVP: " + ev.primary_link + (ev.description ? "\n\n" + ev.description : ""))}`,
        `URL:${ev.primary_link}`,
        "END:VEVENT",
        "END:VCALENDAR"
      ].join("\r\n");
      const blob = new Blob([lines], { type: "text/calendar;charset=utf-8" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${ev.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 40)}.ics`;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 200);
    }
    window.downloadIcs = downloadIcs;

    function toggleStar(key) {
      if (starredSet.has(key)) starredSet.delete(key);
      else { starredSet.add(key); hiddenSet.delete(key); }
      saveSet(STARRED_KEY, starredSet);
      saveSet(HIDDEN_KEY, hiddenSet);
      render();
    }
    window.toggleStar = toggleStar;

    function toggleHide(key) {
      if (hiddenSet.has(key)) hiddenSet.delete(key);
      else { hiddenSet.add(key); starredSet.delete(key); }
      saveSet(HIDDEN_KEY, hiddenSet);
      saveSet(STARRED_KEY, starredSet);
      render();
    }
    window.toggleHide = toggleHide;

    function renderCard(ev) {
      const k = eventKey(ev);
      const isStarred = starredSet.has(k);
      const isHidden = hiddenSet.has(k);
      const gcal = buildGCalUrl(ev);
      const desc = ev.description ? `<p class="desc">${esc(ev.description.slice(0, 185))}${ev.description.length > 185 ? "..." : ""}</p>` : "";
      const calButtons = gcal
        ? `<a class="cal-btn" href="${esc(gcal)}" target="_blank" rel="noopener" title="Add to Google Calendar">+ GCal</a>
           <button class="cal-btn" type="button" onclick="downloadIcs('${esc(k)}')" title="Download .ics calendar file">.ics</button>`
        : "";
      const sourceLink = (ev.rsvp_url && ev.event_url && ev.rsvp_url !== ev.event_url)
        ? `<a class="src-link" href="${esc(ev.event_url)}" target="_blank" rel="noopener">Source</a>`
        : `<span class="src-link">${esc(ev.attendance_label)}</span>`;

      return `
        <article class="card ${ev.is_social_invite ? "social-invite" : ""} ${isStarred ? "is-starred" : ""} ${isHidden ? "is-hidden" : ""}" style="--invite-color:${esc(ev.invite_fg)};">
          <div>
            <div class="card-top-row">
              <div class="badges">
                ${ev.is_new ? '<span class="badge badge-new">NEW</span>' : ''}
                <span class="badge" style="background:${esc(ev.invite_bg)};color:${esc(ev.invite_fg)};">${esc(ev.invite_platform_label)}</span>
                <span class="badge badge-cat" style="color:${esc(ev.category_color)};">${esc(ev.category_label)}</span>
                <span class="badge badge-type">${esc(ev.event_type_label)}</span>
              </div>
              <div class="triage-btns">
                <button class="icon-btn ${isStarred ? "starred" : ""}" type="button" onclick="toggleStar('${esc(k)}')" title="${isStarred ? "Remove bookmark" : "Save event"}">${isStarred ? "&#9733;" : "&#9734;"}</button>
                <button class="icon-btn" type="button" onclick="toggleHide('${esc(k)}')" title="${isHidden ? "Restore event" : "Hide event"}">${isHidden ? "&#8634;" : "&times;"}</button>
              </div>
            </div>
            <h2 class="card-title"><a href="${esc(ev.primary_link)}" target="_blank" rel="noopener">${esc(ev.title)}</a></h2>
            <div class="meta"><strong>${esc(ev.date_display)}</strong> &bull; ${esc(ev.organizer)}</div>
            <div class="location">${esc(ev.location || "Washington, DC")}</div>
            ${desc}
          </div>
          <div class="card-footer">
            <div class="btn-row">
              <a class="rsvp-btn" href="${esc(ev.primary_link)}" target="_blank" rel="noopener">Open ${esc(ev.invite_platform_label)} &rarr;</a>
              ${calButtons}
            </div>
            ${sourceLink}
          </div>
        </article>
      `;
    }

    function renderAgenda(filtered) {
      const groups = new Map();
      for (const ev of filtered) {
        const day = ev.day_heading || "Date TBD";
        if (!groups.has(day)) groups.set(day, []);
        groups.get(day).push(ev);
      }
      const blocks = [];
      for (const [day, list] of groups.entries()) {
        const rows = list.map(ev => {
          const k = eventKey(ev);
          const isStarred = starredSet.has(k);
          const isHidden = hiddenSet.has(k);
          const gcal = buildGCalUrl(ev);
          return `
            <div class="agenda-row ${isHidden ? "is-hidden" : ""}">
              <div class="agenda-main">
                <div class="agenda-time">
                  ${esc(ev.time_only || "All Day / TBD")}
                  &nbsp;<span class="badge" style="background:${esc(ev.invite_bg)};color:${esc(ev.invite_fg)};">${esc(ev.invite_platform_label)}</span>
                  <span class="badge badge-cat" style="color:${esc(ev.category_color)};">${esc(ev.category_label)}</span>
                  ${ev.is_new ? '<span class="badge badge-new">NEW</span>' : ''}
                </div>
                <div class="agenda-title"><a href="${esc(ev.primary_link)}" target="_blank" rel="noopener">${esc(ev.title)}</a></div>
                <div class="agenda-sub">${esc(ev.organizer)} &bull; ${esc(ev.location || "Washington, DC")}</div>
              </div>
              <div class="agenda-actions">
                <a class="rsvp-btn" style="background:${esc(ev.invite_fg)};" href="${esc(ev.primary_link)}" target="_blank" rel="noopener">${esc(ev.invite_platform_label)} &rarr;</a>
                ${gcal ? `<a class="cal-btn" href="${esc(gcal)}" target="_blank" rel="noopener">+ GCal</a>` : ""}
                <button class="icon-btn ${isStarred ? "starred" : ""}" type="button" onclick="toggleStar('${esc(k)}')" title="${isStarred ? "Unsave" : "Save"}">${isStarred ? "&#9733;" : "&#9734;"}</button>
                <button class="icon-btn" type="button" onclick="toggleHide('${esc(k)}')" title="${isHidden ? "Restore" : "Hide"}">${isHidden ? "&#8634;" : "&times;"}</button>
              </div>
            </div>
          `;
        }).join("");
        blocks.push(`
          <section class="agenda-day">
            <div class="agenda-day-header"><span>${esc(day)}</span><span>${list.length} event${list.length === 1 ? "" : "s"}</span></div>
            ${rows}
          </section>
        `);
      }
      return `<div class="agenda-list">${blocks.join("")}</div>`;
    }

    function render() {
      const savedCount = EVENTS.filter(ev => starredSet.has(eventKey(ev))).length;
      const hiddenCount = EVENTS.filter(ev => hiddenSet.has(eventKey(ev))).length;
      savedPill.innerHTML = `&#9733; Saved (${savedCount})`;
      updateFilterBadge();

      if (hiddenCount > 0) {
        toggleHiddenBtn.style.display = "inline";
        toggleHiddenBtn.textContent = showHidden ? `Hide dismissed (${hiddenCount})` : `Show hidden (${hiddenCount})`;
      } else {
        toggleHiddenBtn.style.display = "none";
        showHidden = false;
      }

      const q = searchTerm.trim().toLowerCase();
      const nowSec = Math.max(GENERATED_TS, Math.floor(Date.now() / 1000));
      const maxSec = activeDays === "all" ? Infinity : nowSec + Number(activeDays) * 86400;

      let filtered = EVENTS.filter(ev => {
        const k = eventKey(ev);
        if (!showHidden && hiddenSet.has(k)) return false;
        if (activeView === "new" && !ev.is_new) return false;
        if (activeView === "invites" && !ev.is_social_invite) return false;
        if (activeView === "dinners" && ev.event_type !== "dinner_reception" && ev.event_type !== "networking_mixer") return false;
        if (activeView === "summits" && ev.event_type !== "convention_summit") return false;
        if (activeView === "saved" && !starredSet.has(k)) return false;
        if (activeCat !== "all" && ev.category !== activeCat) return false;
        if (activeDays !== "all" && ev.sort_ts > maxSec) return false;
        if (q) {
          const hay = `${ev.title} ${ev.organizer} ${ev.location} ${ev.description} ${ev.invite_platform_label} ${ev.category_label}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      filtered.sort((a, b) => {
        if (layoutMode === "agenda") {
          return (a.sort_ts - b.sort_ts) || (b.relevance_score - a.relevance_score);
        }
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
        container.innerHTML = `<div class="empty-state">No events match your current filters. Try switching tabs or clearing the search box.</div>`;
        return;
      }

      if (layoutMode === "agenda") {
        container.innerHTML = renderAgenda(filtered);
      } else {
        container.innerHTML = `<div class="grid">${filtered.map(renderCard).join("")}</div>`;
      }
    }

    document.querySelectorAll("#viewFilters .pill").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#viewFilters .pill").forEach(b => b.classList.remove("active", "active-purple", "active-gold"));
        activeView = btn.dataset.view;
        if (activeView === "invites") btn.classList.add("active-purple");
        else if (activeView === "saved") btn.classList.add("active-gold");
        else btn.classList.add("active");
        render();
      });
    });

    document.querySelectorAll("#dateFilters .pill").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#dateFilters .pill").forEach(b => b.classList.remove("active"));
        activeDays = btn.dataset.days;
        btn.classList.add("active");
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

    document.querySelectorAll(".layout-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".layout-btn").forEach(b => b.classList.remove("active"));
        layoutMode = btn.dataset.layout;
        btn.classList.add("active");
        render();
      });
    });

    toggleHiddenBtn.addEventListener("click", () => {
      showHidden = !showHidden;
      render();
    });

    searchInput.addEventListener("input", e => { searchTerm = e.target.value; render(); });
    sortSelect.addEventListener("change", e => { sortMode = e.target.value; render(); });

    filterToggleBtn.addEventListener("click", () => {
      collapsibleFilters.classList.toggle("open");
      updateFilterBadge();
    });

    window.addEventListener("scroll", () => {
      backToTopBtn.classList.toggle("visible", window.scrollY > 360);
    }, { passive: true });

    backToTopBtn.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: "smooth" });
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
_Source scan health: {{ ok_sources }}/{{ total_sources }} direct web sources OK._
"""


def _gcal_timestamps(ev: Event) -> tuple[str, str]:
    if not ev.start_time:
        return "", ""
    start_et = ev.start_time.astimezone(ET_TZ)
    # Date-only (midnight exact) -> all-day calendar range YYYYMMDD/YYYYMMDD
    if start_et.hour == 0 and start_et.minute == 0 and ev.end_time is None:
        end_day = start_et + timedelta(days=1)
        return start_et.strftime("%Y%m%d"), end_day.strftime("%Y%m%d")
    start_utc = start_et.astimezone(timezone.utc)
    end_utc = (
        ev.end_time.astimezone(timezone.utc)
        if ev.end_time and ev.end_time > ev.start_time
        else start_utc + timedelta(hours=2)
    )
    return start_utc.strftime("%Y%m%dT%H%M%SZ"), end_utc.strftime("%Y%m%dT%H%M%SZ")


def _day_and_time_parts(ev: Event) -> tuple[str, str]:
    if not ev.start_time:
        return "Date TBD", "Time TBD"
    st = ev.start_time.astimezone(ET_TZ)
    day_heading = st.strftime("%A, %b %d, %Y").replace(" 0", " ")
    if st.hour == 0 and st.minute == 0:
        return day_heading, "Time TBD"
    hour = st.strftime("%I").lstrip("0") or "12"
    return day_heading, f"{hour}:{st.strftime('%M')} {st.strftime('%p')} ET"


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

    by_key: dict[str, Event] = {}
    for ev in list(upcoming_all) + list(new_events):
        key = str(ev.id) if ev.id is not None else (ev.canonical_url or ev.title)
        if key not in by_key:
            by_key[key] = ev
    dashboard_events = list(by_key.values())

    events_payload: list[dict] = []
    for ev in dashboard_events:
        fg, bg = INVITE_BADGE_COLORS.get(ev.invite_platform, ("#334155", "#f1f5f9"))
        gcal_start, gcal_end = _gcal_timestamps(ev)
        day_heading, time_only = _day_and_time_parts(ev)
        d = ev.to_dict()
        d["is_new"] = (ev.id in new_ids) if ev.id is not None else (ev.emailed_at is None)
        d["is_social_invite"] = ev.invite_platform.is_social_invite
        d["invite_priority"] = ev.invite_platform.priority
        d["invite_fg"] = fg
        d["invite_bg"] = bg
        d["category_color"] = ev.category.badge_color
        d["sort_ts"] = int(ev.start_time.timestamp()) if ev.start_time else 9_999_999_999
        d["gcal_start"] = gcal_start
        d["gcal_end"] = gcal_end
        d["day_heading"] = day_heading
        d["time_only"] = time_only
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
        generated_ts=int(ref.timestamp()),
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
