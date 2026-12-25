# Final Completion Report — ArrowWee's VCT Live Centre

Date: 2026-12-25. Scope: verify the previous agent's reported deployment
(commit `73fac20` on FadeHost), test every command, resolve the GRID
Series State `PERMISSION_DENIED` report, verify roles/scoreboards/stream
links/scheduling, fix safe bugs, deploy, and document evidence.
Secrets were never printed; no credentials were regenerated; no paid
plan was purchased.

## Verification of the handover claims

| Claim | Verdict |
|---|---|
| GRID key exists and Central schedule discovery works | CONFIRMED in production (titles VALORANT id 6; discovery ok) |
| Date variables must be `String` | CONFIRMED (fixed in `73fac20`, still in code) |
| Code committed/pushed as `73fac20`, deployed on FadeHost, bot online | CONFIRMED (panel: Running, deployed `73fac20` 2h before audit; local clone now at `discord-server-project/vct_live_centre`) |
| Series State returned `PERMISSION_DENIED` | SUPERSEDED — current production failure is a query-schema bug (FieldUndefined ×3), root-caused 2026-12-25; fix pushed (`810a39f`), deploy pending quota |
| Slash commands synced | CONFIRMED (7 user + 9 admin commands observed live) |

Note: the claimed project directory did **not** exist in the local
workspace at takeover (no git repo). It was recovered by cloning the
FadeHost-linked GitHub repo `imok-01/arrowwees-vct-tracker` — no work was
restarted or regenerated.

## 1. COMPLETED AND PRODUCTION VERIFIED

- Bot online on FadeHost (free, 24/7), Gateway connected, commands synced.
- `/vct status`, `/vct live`, `/vct upcoming`, `/vct results`,
  `/vct schedule`, `/vct team`, `/vct match`, `/vct admin sync`,
  `/vct admin poll` all exercised live with correct empty-state or real
  data handling (see production_test_report.md).
- Real GRID Central data retrieved: 62 approved major VCT matches stored
  (Champions 2026 Sep/Oct + Jan/Feb 2027), IST/UTC rendering correct.
- Alert roles exist with correct IDs; self-select panel in
  `#vct-live-centre`; subscribe/unsubscribe toggle tested live both ways.
- `#vct-live-centre` channel exists; panel is the only message (no
  duplicates, no fake scoreboards, no test pollution).
- 15-minute reminder scheduling logic + dedup verified (fixtures +
  production loop logs); reminder rows are DB-backed and restart-safe.
- Match history persistence in SQLite (survived 3 redeploys); WAL present.
- Hosting continuity: bot runs independent of owner PC; supervision +
  crash notifications enabled; loops recover after redeploys (observed).
- Bugs fixed **and deployed**: narrow discovery window, missing backfill,
  `/vct upcoming` string-timestamp crash, misleading status/schedule text.

## 2. COMPLETED BUT WAITING FOR A REAL VCT LIVE EVENT

- Live scoreboard updates (series score/map/score-by-map edits) and FINAL
  conversion on the persistent message: code + fixture-tested; first real
  test opportunity is the next live approved match in the poll window
  (stored fixtures begin 14 Jan 2027), **after** the Series State fix deploys.
- Player scorecard map navigation with real per-map player tables
  (same dependency). The `/vct match` shell and no-data state are verified.
- Production 15-minute reminder *delivery* to a role ping (fixtures prove
  scheduling/dedup; first live delivery occurs 15 min before the next
  real fixture start — intentionally not fake-fired in public).

## 3. CONFIGURED BUT NOT YET TESTED

- Stream buttons: sourced only from GRID `streams` / verified
  `config/streams.json`; no stored fixture carries a stream yet, so button
  rendering on a real card is untested. No URLs invented by design.
- VLR button: only via admin-verified `/vct admin set-vlr` URLs; no
  verified URL set yet (by design — no scraping).
- Interactive scorecard buttons/dropdowns on a channel scoreboard message:
  persistent-view re-registration exists (`setup_hook`); needs a published
  match card (poll window) to exercise in production.
- Restart recovery of in-flight live editing mid-match (code-path +
  redeploy continuity observed; mid-match restart untested).

## 4. BLOCKED BY GRID PERMISSIONS

- **Series State currently failing in production** with GraphQL
  `FieldUndefined` for `headshots`, `damageDealt`, `damageTaken`
  (not in the Open Access schema). Fix committed/pushed (`810a39f`,
  `ba9f184`) but **not deployed**: FadeHost free-plan daily deploys were
  exhausted on 2026-12-25 (3 used; panel prompts paid upgrade — declined).
  **Immediate next action:** Redeploy `ba9f184` when quota resets, run
  `/vct admin sync`, confirm `backfilled > 0` and `/vct status` Series
  State success timestamp. Fallback meanwhile: schedules/reminders/results
  shells keep working; past matches show `postponed`, never fabricated scores.
- If genuine `PERMISSION_DENIED` appears after that fix on real finished
  VCT series: obtain/confirm a **Riot Games Open Access** key
  (https://riot.grid.gg/register, existing account) and set it as
  `GRID_API_KEY` in FadeHost. That is the precise entitlement required;
  there is nothing to bypass.

## 5. BLOCKED BY HOSTING

- Only the daily free-deploy quota (above). No other hosting blocker:
  service running, disk/memory healthy, DB persistent across deploys.
  Residual risk noted: DB path not pinned via `VCT_DB_PATH`; back up
  `data/` before risky redeploys (it has survived every redeploy so far).

## 6. BLOCKED BY USER AUTHORIZATION

- None outstanding except the conditional GRID step in §4 (only if
  PERMISSION_DENIED persists post-fix): owner sign-in at riot.grid.gg to
  generate/confirm the Riot OA key. Everything else above was completed
  under the standing authorization without purchases or credential changes.

## Commands/deployments ledger (2026-12-25)

- Deployed during audit: `c2ddedd` (window+backfill), `38d7460` (timestamp fix).
- Pushed, awaiting redeploy: `810a39f` (OA schema fields), `ba9f184` (postponed retry).
- Env change: `VCT_DISCOVERY_BACK_DAYS=90` on FadeHost (historical backfill).
- Discord changes: none destructive; one Pacific subscribe→unsubscribe test cycle (restored).
