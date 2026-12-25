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
