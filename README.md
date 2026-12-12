# DC Moderate, Conservative & Corporate Event Tracker

A zero-config recurring bot that scans daily for upcoming in-person Washington, D.C. events hosted by **conservative/center-right**, **moderate/bipartisan**, **corporate/policy-media**, and **D.C. tech/defense** organizations—highlighting direct **Partiful, Luma, SplashThat, Eventbrite, and RSVP invite links**.

## Live Dashboard

- **Web Dashboard:** https://thefoxisinthehenhouse.github.io/dc-event-tracker/
  - Filter by **New Today**, **Direct Invites**, **Dinners & Receptions**, **Conventions & Summits**, **★ Saved**, **Date Range** (7d / 14d / 30d), and **Affiliation**.
  - Switch between **Cards** and **Agenda by Day**, add any event with one click (**+ GCal** or **.ics**), and **Star / Hide** events (persisted in your browser).
- **Auto-Refreshed Daily:** Runs remotely every morning at **8:00 AM EST** (13:00 UTC) via GitHub Actions (`.github/workflows/daily-scan.yml`), even when your computer is off.
- **Trigger Anytime:** Go to **Actions** → **Daily DC Events Scan & Publish** → **Run workflow**.

## Optional: Enable Cloud AI Discovery for Partiful, SplashThat & WAF-Protected Orgs

To let the daily GitHub Action also hunt down unlisted **Partiful (`partiful.com/e/...`)** and **SplashThat** invites plus Cloudflare-protected org calendars (AEI, Heritage, POLITICO Live, Axios Live, FDD, IWF):

1. Get a free Gemini API key from https://aistudio.google.com/apikey.
2. In your GitHub repo, go to **Settings → Secrets and variables → Actions → New repository secret**.
3. Name it `GEMINI_API_KEY` and paste your key. The daily workflow will automatically run `python -m dc_events ai-discover` (using `gemini-4-hydrogen` with Google Search grounding) on every run.

## Customizing Sources

Edit [`config/sources.yaml`](config/sources.yaml) directly on GitHub (or locally and push) to add or toggle D.C. organizations, Luma hubs, or Eventbrite queries.
