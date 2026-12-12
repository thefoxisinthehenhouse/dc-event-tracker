# DC Moderate, Conservative & Corporate Event Tracker

A zero-config recurring bot that scans daily for upcoming in-person Washington, D.C. events hosted by **conservative/center-right**, **moderate/bipartisan**, **corporate/policy-media**, and **D.C. tech/defense** organizations—highlighting direct **Partiful, Luma, SplashThat, Eventbrite, and RSVP invite links**.

## Live Dashboard

- **Web Dashboard:** https://thefoxisinthehenhouse.github.io/dc-event-tracker/
- **Auto-Refreshed Daily:** Runs remotely every morning at **8:00 AM EST** (13:00 UTC) via GitHub Actions (`.github/workflows/daily-scan.yml`), even when your computer is off.
- **Trigger Anytime:** Go to the **Actions** tab → **Daily DC Events Scan & Publish** → **Run workflow**.

## Customizing Sources

Edit [`config/sources.yaml`](config/sources.yaml) directly on GitHub (or locally and push) to add or toggle D.C. organizations, Luma calendars, or Eventbrite queries.

## Local Usage (Optional)

```powershell
& "c:\Event tracker\.venv\Scripts\python.exe" -m dc_events scan
& "c:\Event tracker\.venv\Scripts\python.exe" -m dc_events digest
```
