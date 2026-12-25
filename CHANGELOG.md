# Changelog — ArrowWee's VCT Live Centre

## 2026-12-25 — production verification & fixes

- Verified deployed state: FadeHost running `73fac20`, bot online,
  commands synced; recovered local codebase by cloning
  `imok-01/arrowwees-vct-tracker` into `discord-server-project/vct_live_centre`.
- Tested live: `/vct status|live|upcoming|results|schedule|team|match`,
  `/vct admin sync|poll`; alert-panel Pacific toggle subscribe/unsubscribe.
- `c2ddedd` (deployed): discovery window 10d → 45d forward / 21d back;
  silent Series State backfill for past matches (no channel flooding, no
  reminders for past matches); clearer schedule/status empty-state text;
  `/vct status` now reports Series State access + last discovery.
  Result: approved matches 0 → 34 (then 62 with 90d back window env).
- `38d7460` (deployed): time formatters accept ISO strings from DB rows.
  Fixed production crash in `/vct upcoming`
  (`'str' object has no attribute 'astimezone'`), verified live with real
  Jan 2027 fixtures (IST + UTC correct).
- Root-caused Series State failures: OA schema has no
  `headshots`/`damageDealt`/`damageTaken` on `GamePlayerState`
  (GraphQL `FieldUndefined`, not a permission denial with current code).
- `810a39f` (pushed, pending redeploy): removed those fields from
  `SERIES_STATE_QUERY`; ADR/HS% render "—" when provider data is absent
  (ACS/KAST/Rating remain explicitly unavailable, never invented).
- `ba9f184` (pushed, pending redeploy): silent backfill retries
  `postponed` rows as well as `upcoming`.
- FadeHost env: added `VCT_DISCOVERY_BACK_DAYS=90` for historical backfill.
- Docs: added README, production/api/hosting/deployment/operations/recovery
  guides, DB schema, Discord app setup, real-API test results, production
  test report, final completion report, and this changelog.
- Blocked item: FadeHost free daily deploys exhausted (3 used); redeploy
  `ba9f184` on quota reset, then confirm Series State success.

## Earlier

- `73fac20`: fix GRID discovery GraphQL date variables to `String`; `.env.example`.
- `bd0e7b0`: initial VCT Live Centre bot (discovery, reminders, polling,
  scoreboards/scorecards, alert panel, admin commands).


## 2026-12-26 — key rotation, fresh-key verification, deploy still pending

- `24eaf42` (pushed): restore `... on GamePlayerStateValorant { headshots damageDealt damageTaken }` in `SERIES_STATE_QUERY`; real Series State test on `3024729` passes locally with ADR/HS% and maps.
- GRID keys: rotated after two keys were shared in chat; both shared keys regenerated/revoked. Fresh 40-char key stored only in local `.env` and FadeHost env; verified FadeHost copy matches without printing it.
- Production restarted on env save: running `38d7460`, Gateway connected, 62 approved matches updated, 0 errors.
- Alert roles set `mentionable=true` (permissions stay `0`).
- `/vct status` live: Series State success still `never`; deploy `24eaf42` blocked by free daily deploy quota (next in about 18 hours from 2026-12-26 01:20 IST).


## 2026-12-26 — extra GRID scorecard fields

- Live check on series `3024729` confirmed the Open Access key returns `damageTaken`, `firstKill`, map/series `duration`, `weaponKills` (populated), `multikills` (empty for this finished series), and team totals.
- Added to stored player/game data and scorecards: DT (damage taken), FK (first kill of map), map duration, series duration, and per-map/series team totals (K/D/A, damage, damage taken, HS%, first kills).
- Added backward-compatible SQLite columns for existing deployments; tests pass (9).
