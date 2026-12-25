# Operations Runbook — VCT Live Centre

## Daily health check (2 minutes)

1. In Discord `#bot-commands`: run `/vct status`.
   Healthy: GRID configured yes · Last Central success recent (≤15 min) ·
   Last discovery recent (ok) · Last error none · stored matches plausible.
   "Series State access: never succeeded yet" is expected **only** until
   commit `ba9f184` is deployed (see api_configuration.md).
2. FadeHost panel → bot Overview: status Running, "Now running \<commit\>"
   matches the expected production commit; console tail shows Poll lines
   every minute with errors 0.
3. `#vct-live-centre`: alert panel present; scoreboard messages only for
   matches in/after their poll window (cards are created near start time,
   not days ahead for every fixture).

## Routine operations

- Force schedule refresh: `/vct admin sync` (ephemeral result incl.
  approved/new/updated/cancelled/backfilled/backfill_errors).
- Force state poll + reminders: `/vct admin poll`.
- Filter problem (a real VCT event is missing): check tournament name in
  GRID via `/vct admin allow-event <exact tournament name>`, then sync.
  Wrongly included event: `/vct admin block-event <name>`, then sync.
- Match cancelled/postponed officially: automatic after two complete syncs
  absent from the official window; manual override `/vct admin cancel <id>`.
- VLR link (admin-verified exact match page only): `/vct admin set-vlr`.
  Never scrape VLR; the button appears only with a verified URL.
- Broadcast buttons come only from GRID `streams` or `config/streams.json`
  verified listings; never invent URLs.

## Incident signals

- `/vct status` Last error non-empty or Central success stale >30 min:
  check FadeHost console for GRID HTTP/GraphQL errors; confirm
  `GRID_API_KEY` still present in FadeHost env (masked). Do not regenerate
  keys reflexively — first check expiry/entitlement in the GRID portal.
- Bot offline in Discord: FadeHost Overview → check crash loop card;
  Crash Doctor usually names the cause (missing env var was the historic
  failure on 2026-12-25 setup). Fix env, bot auto-restarts on save.
- "The application did not respond" once is usually the bot being busy
  during a discovery sync; retry after a minute. Repeated failures =
  console traceback — read the newest ERROR lines before changing code.
- Reminders not firing: `/vct admin poll` output shows due/sent counts;
  check the match's scheduled time changed (reminder is re-dated on
  reschedule) and that members actually hold the alert role (self-select
  only — never assign roles for members).

## Alert-role mappings (verified 2026-12-25)

| Role | ID | Panel button in #vct-live-centre |
|---|---|---|
| VCT Match Alerts | 1586000506696769667 | yes |
| VCT Americas Alerts | 1586000509012021288 | yes |
| VCT EMEA Alerts | 1586000511461761034 | yes |
| VCT Pacific Alerts | 1586000513885806602 | yes (toggle tested) |
| VCT China Alerts | 1586000516989718589 | yes |

Reminder text pings the main role and/or the regional role per
`config/guild.json` + env overrides; members opt in/out via panel buttons.

## Timezones

- Display: IST (Asia/Kolkata, UTC+5:30) primary + UTC; Discord localized
  timestamps (`<t:...>`) in cards/schedule.
- Reminder due = official start − 15 min, stored in UTC in the DB.
