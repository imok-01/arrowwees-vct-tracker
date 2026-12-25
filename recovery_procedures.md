# Recovery Procedures — VCT Live Centre

## Before any production code change

1. Record current production commit (FadeHost Overview → "Now running …").
2. `git log --oneline -5` locally; ensure working tree is clean or commit WIP first.
3. Download a DB backup: FadeHost → Files → `data/` → download
   `vct_tracker.sqlite3` (stop the bot first if a consistent copy matters;
   WAL mode means a hot copy can miss recent transactions).
4. Run local checks: `python -m compileall vct_bot main.py` and the fixture
   test script used on 2026-12-25 (fake GRID service tests: backfill,
   reminders, dedup, denied-state fallback).

## Deploy

1. Commit + push to `main` on GitHub (`imok-01/arrowwees-vct-tracker`).
2. FadeHost → bot Overview → **Redeploy (pull latest)**.
   Free plan: pushes do not auto-deploy; daily free deploys are limited
   (3/day observed). If the button opens an upgrade dialog, quota is
   exhausted — wait for reset; do not buy a plan without owner approval.
3. Confirm "Now running \<new commit\>", console shows Gateway connected +
   "Synced /vct commands", then run `/vct status` and `/vct admin sync`
   in Discord.

## Rollback

- FadeHost → Deploys → roll back to the previous commit (history kept,
  last 20 deploys), or push a revert commit and Redeploy.
- DB schema is additive (`CREATE TABLE IF NOT EXISTS`); older code runs
  against a newer DB safely for the tables it knows.

## Bot down / crash loop

1. FadeHost console first lines — missing env var is the historic cause.
2. Settings → Environment variables: confirm names exist (values masked):
   `DISCORD_TOKEN`, `GRID_API_KEY`, guild/channel/role IDs.
3. Save triggers restart. Watch console for "VCT Tracker online".
4. Never paste tokens/keys into Discord tickets or chat while debugging.

## GRID failures

- Central stale: check `/vct status` last error; verify key in FadeHost env;
  test titles query entitlement in the GRID portal (existing account only).
- Series State failing: read the exact GraphQL error (FieldUndefined vs
  PERMISSION_DENIED mean different fixes — see api_configuration.md).
  Bots keep schedules/reminders working with stale-state fallbacks meanwhile.
- Rate limits: client spaces Central ≥3.1 s and Series ≥10.1 s/series;
  429s back off automatically. Do not raise poll frequency above these.

## Data safety rules

- Never delete `data/vct_tracker.sqlite3` or the `matches`/`reminders` rows
  to "fix" duplicates — use admin cancel/block operations.
- Never delete historical scoreboard messages in `#vct-live-centre`.
- Test fixtures belong in local/temp DBs or ephemeral command output,
  never as fake matches in the production channel.
