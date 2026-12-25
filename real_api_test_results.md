# Real API Test Results — GRID (production evidence)

Date: 2026-12-25. Environment: production bot on FadeHost + live Discord
guild. No secrets are recorded here; values below are API-visible data only.

## Central Data (schedules) — PASS

- Authenticated `titles` query: VALORANT title ID `6` resolved by the bot.
- Discovery (`allSeries`, ESPORTS, VALORANT title):
  - 10-day forward window (old default): `approved 0` — off-season gap
    (25 Dec → 4 Jan has no approved major VCT fixtures), repeatedly logged
    every 15 min with `ok: True, warnings: [], error: None`.
  - Widened code window (−21d/+45d, commit `c2ddedd`): `approved 34, new 34`.
  - 90-day back window env (2026-12-25): `approved 62, new 28, updated 34`
    (2026 Champions Sep–Oct series + Jan/Feb 2027 fixtures).
- Sample real stored fixtures (from `/vct upcoming`, 2026-12-25):
  Knockouts/TBD-1 vs TBD-2 14 Jan 2027 16:00 UTC (09:30 PM IST), then
  daily 16:00/19:00 UTC slots 15–17 Jan 2027 — IST conversion correct.
- Sample real stored history (from `/vct team 100 Thieves`):
  Champions 2026 matches 27 Sep–17 Oct 2026 (T1, FUT, G2, NRG, Nongshim,
  Vitality) — stored as `postponed` pending Series State resolution
  (see below); `/vct match 3006362` resolves to
  "VCT GROUP A — 100 Thieves vs T1" scorecard shell with
  "No map data is available yet" (graceful degradation, nothing invented).

## Series State (live) — FAILING WITH KNOWN CAUSE, FIX NOT YET DEPLOYED

- `/vct status`: Last Series State success `never` (through 2026-12-25 16:03Z).
- Production console (backfill polls, series 3006362/3006370, commit `38d7460`):
  `GridError: GRID GraphQL error: Validation error (FieldUndefined@[.../headshots]); ... damageDealt ... damageTaken`
- Interpretation: the OA endpoint accepted the request and validated against
  the OA schema — those three fields do not exist in OA `GamePlayerState`.
  This is a client query bug, **not** (currently) an entitlement denial.
  The earlier reported `PERMISSION_DENIED` is consistent with testing the
  commercial `api.grid.gg` URL or a pre-fix query; the code already uses
  `api-op.grid.gg` for both APIs.
- Fix: commit `810a39f` (remove the three fields) + `ba9f184` (retry
  postponed rows). Pushed to GitHub; **redeploy pending** (FadeHost free
  daily deploys exhausted 2026-12-25).
- Next verification after redeploy: `/vct admin sync` → expect
  `backfilled > 0, backfill_errors 0`; `/vct status` → Series State success
  timestamp set; `/vct match 3006362` → map/player data populated.
  If errors become genuine `PERMISSION_DENIED` on real finished VCT series,
  obtain a Riot Games Open Access key at https://riot.grid.gg/register with
  the existing account and replace `GRID_API_KEY` in FadeHost (see
  api_configuration.md). Do not bypass restrictions.

## Fixture tests are NOT a substitute

Local fake-GRID tests passed 2026-12-25 (21 checks: classification,
window defaults, silent backfill-to-FINAL without publishing, future
reminder + dedup, permission-denied fallback). They validate logic only;
the production verdicts above come from live GRID responses.
