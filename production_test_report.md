# Production Test Report — VCT Live Centre

Date: 2026-12-25. Production: FadeHost `arrowwees-vct-tracker`.
Deployed commit during most tests: `38d7460` (after `c2ddedd` earlier same day).
Latest pushed: `ba9f184` (pending redeploy — free daily deploys exhausted).

## Slash commands (live, #bot-commands, ephemeral)

| Command | Result |
|---|---|
| `/vct status` | PASS — GRID configured yes; Central success 2026-12-25T16:03:53Z; Series State never; Last discovery ok 16:03:53Z; stored upcoming 34 (pre-90d widening) |
| `/vct live` | PASS (empty state) — "No live approved major VCT matches right now." |
| `/vct upcoming` | PASS after fix — real Jan 2027 fixtures with IST+UTC (14 Jan 2027 09:30 PM IST / 16:00 UTC …). Before fix `38d7460`: crashed `AttributeError: 'str' object has no attribute 'astimezone'` (found via console traceback) |
| `/vct results` | PASS (empty state correctly reported while history unresolved) |
| `/vct schedule` | PASS — grouped fixtures (Knockouts, Jan 2027) with Discord timestamps |
| `/vct team 100 Thieves` | PASS — real Champions 2026 fixtures listed (status postponed pending Series State) |
| `/vct match 3006362` | PASS — resolves "100 Thieves vs T1" scorecard; graceful "No map data is available yet" (no fabricated stats) |
| `/vct admin sync` | PASS — `{'ok': True, 'approved': 0→34→62 depending on window, ...}`; backfill fields present |
| `/vct admin poll` | PASS — `Poll: {'polled': 0, 'errors': 0} · Reminders: {'due': 0, 'sent': 0, 'skipped': 0, 'failed': 0}` |

Not re-run live (destructive-ish or panel already configured):
`admin setup-alerts` (panel already posted once — avoid duplicates),
`admin set-channel/set-alerts-role` (already correct in guild.json/env),
`allow/block-event`, `cancel`, `set-vlr` (no target match needed).

## GREEN: alerts panel buttons

Clicked **VCT Pacific Alerts** in `#vct-live-centre`:
"Subscribed to VCT Pacific Alerts." → clicked again:
"Unsubscribed from VCT Pacific Alerts." Toggle works both ways; no
auto-assignment; owner state restored after test.

## GREEN: scheduler / reminders (fixture-verified, production-consistent)

- Poll loop every 60 s visible in FadeHost console; reminders due 0 while
  next matches are weeks away (correct).
- Fixture tests: future match gets pending reminder at T−15m; sending once;
  second run due 0 (dedup); past matches get no reminder.
- Production reminder delivery to a real Jan match is **configured but not
  yet tested live** (first due reminders occur 15 min before the next
  stored fixture near real match times; do not fake-fire in public).

## GREEN: hosting

- FadeHost: Running, deployed `38d7460` ≠ pushed `ba9f184` (quota).
- Gateway connected; commands synced; console poll/discovery loops healthy.
- DB file present with WAL; survived 3 redeploys.
- Restart recovery: persistent views re-registered in `setup_hook`;
  reminders/matches are DB-backed (by code + observed redeploy continuity).

## RED / pending

- **Series State polls failing in production** (query FieldUndefined ×3).
  Fix `810a39f`+`ba9f184` pushed, awaiting redeploy when free quota resets.
  Until then: no live map scores, no finished-state resolution (past
  matches sit at `postponed`), scorecards show the no-data state.
- Live scoreboard editing (LIVE updates, FINAL conversion) cannot be
  production-verified until Series State succeeds **and** a real match is
  in its poll window. Fixture tests cover the rendering/state machine.
- Player scorecard map navigation/buttons: code path exercised via
  `/vct match` shell; per-map player tables need real Series State data
  (post-redeploy verification step: open `3006362` again).

## Bugs found & fixed this session (all deployed except where noted)

1. Discovery window too narrow (10d) → 45d forward / 21d back (`c2ddedd`, deployed).
2. No historical backfill → silent Series State backfill, no reminders for
   past matches, no channel flooding (`c2ddedd`, deployed).
3. `/vct upcoming` crash on string timestamps → render helpers accept
   `str|datetime` (`38d7460`, deployed — verified live after).
4. Series State query used OA-absent fields → removed; ADR/HS% show "—"
   (`810a39f`, **pending deploy**).
5. Backfill missed `postponed` rows → included (`ba9f184`, **pending deploy**).
6. Misleading empty-state texts in schedule/status → corrected (`c2ddedd`).

## Local automated tests (2026-12-25)

Temp fixture script (fake GRID + temp SQLite): 21/21 PASS — filter
classification (Champions/Kickoff approved, Challengers excluded),
settings defaults (45/21/15m), wide-window sync (approved 2, new 2),
silent backfill to `finished` 2–1 with no card/reminder, future reminder
send + dedup, results persistence, permission-denied fallback
(backfill_errors counted, status not fabricated). Re-run after edits:
still 21/21. Python `compileall` clean.


## Update 2026-12-26 — live checks after key rotation

| Check | Observed result |
|---|---|
| FadeHost bot state | Running `38d7460`; restart logged Gateway connected and bot online |
| Discovery after restart (new key) | ok; approved 62, new 0, updated 62, backfilled 0, errors 0 |
| `/vct status` live | Central success 2026-12-25T19:48:40Z; Series State `never`; stored 34 upcoming, 0 live, 0 finished, 28 postponed, 0 cancelled |
| `/vct match 3024729` live | `Match not found.` (series not in stored table; acceptable, not a scorecard test) |
| Local GridClient/API with new key | Central titles 69; Series State 3024729 succeeds with `24eaf42` |
| Deploy latest | BLOCKED: 3/3 free daily deploys used; next in about 18 hours |
