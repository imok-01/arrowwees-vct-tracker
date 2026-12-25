# API Configuration — GRID

Last verified: 2026-12-25.

## Endpoints in use (code: `vct_bot/grid_client.py`)

- Central Data: `https://api-op.grid.gg/central-data/graphql`
- Series State: `https://api-op.grid.gg/live-data-feed/series-state/graphql`
- Auth: `x-api-key` header. Key from `GRID_API_KEY` env (FadeHost/local `.env`); never printed.

These are the **Open Access** (`api-op`) URLs. Using the commercial
`https://api.grid.gg/...` URLs with an Open Access key is a known cause of
`PERMISSION_DENIED` errors (GRID help centre). The codebase already uses
`api-op` for both APIs — verified in `grid_client.py` lines 17–18.

## Titles

`titles` query returns VALORANT with title ID `6` (verified by previous agent;
bot resolves it dynamically via `find_valorant_title_id`, cached 24 h).

## Central Data (schedules) — WORKING

- Discovery query variables must be `String` ISO timestamps (fixed in `73fac20`).
- Production evidence 2026-12-25: last Central success `2026-12-25T16:03:53Z`;
  discovery with the old 10-day forward window found 0 approved matches
  (off-season gap), widened window (45d forward / 21d back) found 34, then 62
  approved with a 90-day back window. Filter failures are not API failures.
- Rate handling: 3.1 s spacing between Central requests (OA limit 20/min),
  pagination 50/page, up to 20 pages per discovery.

## Series State (live data) — ROOT CAUSE FOUND, FIX PENDING DEPLOY

Previous symptom: `PERMISSION_DENIED`, "Last Series State success: never".

2026-12-25 production logs (commit `38d7460`, backfill polls) show the actual
current failure is **not** permission denied:

```
Validation error (FieldUndefined@[seriesState/games/teams/players/headshots])
Validation error (FieldUndefined@[seriesState/games/teams/players/damageDealt])
Validation error (FieldUndefined@[seriesState/games/teams/players/damageTaken])
```

`headshots`, `damageDealt`, `damageTaken` do not exist on `GamePlayerState`
in the Open Access schema (the OA docs example only uses kills/deaths).
Fix in commit `810a39f`: removed those three fields from
`SERIES_STATE_QUERY`; ADR/HS% now render as unavailable ("—") instead of
invented 0.0 values. All other requested fields validated fine.

**State:** fix is pushed to GitHub (`ba9f184` includes it) but **not deployed**
— FadeHost free-plan daily deploys were exhausted on 2026-12-25. Redeploy,
then run `/vct admin sync` and check `/vct status` ("Series State access")
plus one past-match backfill to confirm success.

If, after redeploy, errors change to genuine `PERMISSION_DENIED` on a real
finished VCT series ID, the remaining entitlement step is: sign in at
https://riot.grid.gg/register (Riot Games Open Access, launched 12 Nov 2026,
free for community/hobbyist projects) and generate the Riot OA key for the
existing account, then set it as `GRID_API_KEY` in FadeHost. Do not bypass
GRID restrictions, do not create a second account, and do not regenerate the
existing key unless GRID directs you to.

## Fallback behaviour while Series State is unavailable

- Schedules, upcoming fixtures, team/match lookups, and alerts panel keep working.
- Past-due matches whose state cannot be fetched are marked `postponed`
  (never fabricated as finished) and retried by the silent backfill once
  Series State works (backfill scan includes `postponed` rows since `ba9f184`).
- `/vct status` distinguishes: Central success vs Series State success,
  plus "Series State access: never succeeded yet …" until the first success.
- Live views show last-known data with stale indicators; the bot does not
  invent scores.

## Open Access limits relevant here

- Delayed data (~5 min) by design.
- Series Events (WebSocket), File Download, Stats Feed are not included in OA.
- `ACS`, `KAST`, and Rating are not provided by GRID Open Access for this
  feed; scorecards label them unavailable and never invent values.
