# ArrowWee's VCT Live Centre

Automated VALORANT Champions Tour tracking inside the ArrowWee's Discord
server: official schedule discovery from GRID Open Access, 15-minute match
reminders to self-selected alert roles, persistent scoreboard messages in
`#vct-live-centre`, and interactive player scorecards.

## Status at a glance (2026-12-26)

- Production bot (FadeHost, free plan): **running commit `38d7460`**,
  online and connected to the Discord Gateway after the GRID key rotation.
- Latest pushed code fix: **`24eaf42`**; latest docs commit: **`5eefa7b`** — both awaiting a FadeHost redeploy.
  The free plan allows 3 deploys per day; all 3 were used on 2026-12-25,
  so the next deploy is available about 18 hours after 2026-12-26 01:20 IST
  (about 2026-12-26 19:20 IST / 13:50 UTC). It contains the fixed Series
  State query with the VALORANT player stat fragment.
- GRID Central Data (schedules): working. `/vct status` in production shows
  62 approved matches stored: 34 upcoming, 28 postponed, 0 live, 0 finished.
- GRID Series State: **local real-API test passes** on past series
  `3024729` with the current key and `24eaf42` (teams, maps, player
  ADR/HS%/K/D). Production `/vct status` still shows `never succeeded`
  because `24eaf42` is not deployed yet. After the redeploy, run
  `/vct admin sync` and check `/vct status` for a Series State success time.
- GRID API key: both keys that were shared in chat were regenerated and
  revoked. The current key exists only in local `.env` and FadeHost env.
- Alert roles: all five are non-permission (`permissions=0`) and now
  `mentionable=true`, so the bot can ping them without `mention_everyone`.
  Self-select panel is in `#vct-live-centre`.

See `production_test_report.md` and `final_completion_report.md` for the
full verified/blocked breakdown.

## Commands

User commands (ephemeral):

- `/vct status` — GRID connection, last Central/Series successes, discovery
  freshness, stored-match counts, stale-live count.
- `/vct live` — currently live approved major VCT matches.
- `/vct upcoming` — next stored upcoming major matches (IST + UTC).
- `/vct results` — recently completed matches (persisted history).
- `/vct schedule` — upcoming fixtures grouped by event.
- `/vct team <name>` — a team's stored matches and results.
- `/vct match <series_id>` — detailed scorecard (interactive view).

Admin commands (Manage Server):

- `/vct admin sync` — run official schedule discovery now.
- `/vct admin poll` — poll active match states + send due reminders now.
- `/vct admin set-channel`, `/vct admin set-alerts-role`,
  `/vct admin setup-alerts` — channel and alert-role panel setup.
- `/vct admin allow-event` / `block-event` — filter overrides.
- `/vct admin cancel` — cancel a match and skip its reminder.
- `/vct admin set-vlr` — save an admin-verified VLR.gg match URL.

## How it works

1. **Discovery (every 15 min):** GRID Central Data (`api-op.grid.gg`) for
   VALORANT series in a rolling window (21 days back, 45 days forward by
   default; production env currently widens the back window to 90 days for
   historical backfill). Series are approved only if the tournament matches
   the editable allowlist in `config/competitions.json` (official VCT
   include + phase patterns, minus exclusions such as Challengers,
   Game Changers, Premier, Esports World Cup).
2. **Reminders:** one pending reminder per future match, due 15 minutes
   before the official start; sent to the regional alert role(s) members
   self-selected in `#vct-live-centre`. Duplicates are prevented by the
   reminders table status transitions.
3. **Polling (every 60 s):** matches inside the live window are polled via
   the Series State API; the persistent channel message is edited in place
   (UPCOMING → LIVE → FINAL). Historical messages are never deleted.
4. **Silent backfill:** past-due approved matches are resolved via Series
   State without posting channel messages, so `/vct results` and history
   are correct without flooding the channel.

## Layout

- `main.py` — entry point.
- `vct_bot/` — bot, GRID client, queries, service, database, rendering,
  competition filter, config.
- `config/` — `competitions.json` (filter), `streams.json` (verified
  official broadcast links), `guild.json` (guild/channel/role IDs).
- `data/vct_tracker.sqlite3` — production database on FadeHost (WAL mode).

## Configuration

Environment variables (never commit real values; see `.env.example`):
`DISCORD_TOKEN`, `GRID_API_KEY`, `DISCORD_GUILD_ID`, `VCT_CHANNEL_ID`,
`VCT_ALERTS_ROLE_ID`, `VCT_AMERICAS_ALERTS_ROLE_ID`, `VCT_EMEA_ALERTS_ROLE_ID`,
`VCT_PACIFIC_ALERTS_ROLE_ID`, `VCT_CHINA_ALERTS_ROLE_ID`, `VCT_DB_PATH`,
`VCT_DISCOVERY_DAYS`, `VCT_DISCOVERY_BACK_DAYS`,
`VCT_DISCOVERY_INTERVAL_SECONDS`, `VCT_POLL_INTERVAL_SECONDS`,
`VCT_REMINDER_MINUTES`, `VCT_DATA_DELAY_MINUTES`, `VCT_STALE_SECONDS`,
`VCT_LOG_LEVEL`.

## Operations

See `operations_runbook.md` (daily checks, incidents), `recovery_procedures.md`
(restarts, rollback, DB safety), `deployment_guide.md` (GitHub → FadeHost),
`hosting_configuration.md` (FadeHost specifics), `api_configuration.md`
(GRID access), `discord_application_setup.md`, and `database_schema.md`.
