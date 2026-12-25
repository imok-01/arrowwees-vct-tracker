# Hosting Configuration — FadeHost

Last verified: 2026-12-25 (signed in to the FadeHost panel as the server owner
via Discord OAuth; values below are names/status only, no secrets).

## App

- Name/ID: `arrowwees-vct-tracker` (`bot_f61774c9b6484fc7ab84e367759f72f9`).
- Plan: Free — 256 MB RAM, 3 GB disk, 24/7 (no sleep), 1 GB/day traffic.
- Status: Running. Console shows Gateway connection, command sync, minute
  poll loop, 15-minute discovery loop.
- Memory at inspection: ~16/256 MB. Disk: ~37 MB / 3 GB.

## Source & deploys

- Repo: `https://github.com/imok-01/arrowwees-vct-tracker`, branch `main`.
- "No deploy on push": on the free plan a push does **not** auto-deploy.
  Use Overview → **Redeploy (pull latest)** in the panel.
- Free deploys are limited per day (panel showed "2 of 3 free deploys left"
  before the 2026-12-25 redeploys; quota exhausted that day — the button then
  opens an upgrade dialog. Do not purchase; wait for the daily reset).
- Deploy history (rollback available): `73fac20` → `c2ddedd` → `38d7460`.
  Next deploy target: `ba9f184`.
- A push to GitHub is **not** production until Redeploy is pressed and the
  panel shows "Now running \<commit\>".

## Environment variables (FadeHost → Settings, values masked)

Present: `DISCORD_TOKEN`, `DISCORD_GUILD_ID`, `VCT_CHANNEL_ID`,
`VCT_ALERTS_ROLE_ID`, `VCT_AMERICAS_ALERTS_ROLE_ID`, `VCT_EMEA_ALERTS_ROLE_ID`,
`VCT_PACIFIC_ALERTS_ROLE_ID`, `VCT_CHINA_ALERTS_ROLE_ID`, `GRID_API_KEY`,
`VCT_DISCOVERY_BACK_DAYS=90` (added 2026-12-25).
Saving env vars restarts the bot automatically.

## Persistence & restart behaviour

- Bot remains online independent of the owner's PC (FadeHost container).
- Process runs under FadeHost supervision; console shows repeated runs and
  crash notifications by email/webhook are enabled (crashed/back-online/deployed
  checkboxes on; no alert webhook URL configured).
- SQLite DB `data/vct_tracker.sqlite3` (+WAL) present in Files and survived
  three redeploys. `VCT_DB_PATH` is not overridden, so the DB sits in the app
  workspace; treat a backup download as mandatory before risky changes.
- Scheduler state is in the DB (reminders table), so pending 15-minute
  reminders survive process restarts and are re-evaluated by the poll loop.
- Logs kept 3 days on free plan (panel: "Search the kept logs").

## Not configured / paid-only

- Terminal tab: paid upsell ($3/mo) — not used; diagnostics were done via
  Discord commands + console logs.
- Web address disabled (not needed; bot has no HTTP surface).
- No custom domain, no database add-on (SQLite file is sufficient).
