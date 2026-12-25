# Database Schema — VCT Live Centre

SQLite, WAL mode, single file `data/vct_tracker.sqlite3` (production on
FadeHost). Schema is created idempotently (`CREATE TABLE IF NOT EXISTS`),
so older code runs on newer DBs. Source: `vct_bot/database.py`.

## Tables

### `settings` (key/value JSON)
Guild-bot configuration set at runtime: target channel, alerts role,
regional role IDs, alerts panel message ID, event allow/block lists,
`target_channel_id` overrides from admin commands.

### `matches`
One row per GRID series. Key columns:
`id` (GRID series ID, PK), `event_id`, `tournament_name`, `event_name`,
`title_name`, `region` (Americas/EMEA/Pacific/China/International/Unknown),
`taxonomy` (Kickoff/Stage 1/Stage 2/Masters/C_masters/Champions/VCT),
`scheduled_at` (UTC ISO), `format_name/short`, `team1_*`/`team2_*`
(id, name, short, logo), `status`
(`upcoming|live|finished|postponed|cancelled`), `series1/series2`,
`current_map*`, `winner_team_id`, `stream_url`, `vlr_url`, `vlr_verified`,
`channel_id`, `message_id`, `render_hash` (edit dedup),
`reminder_sent_at`, `data_updated_at`, `last_success_at`, `last_fetch_at`,
`stale`, `missing_syncs` (cancellation: absent from 2 complete syncs),
`live_started_at`, `finished_at`, `created_at`, `updated_at`.

### `reminders`
PK `match_id` → status machine: `pending → sent | failed | skipped_live |
skipped_cancelled | skipped_postponed`; `due_at` = scheduled − 15 min
(configurable), `scheduled_at` snapshot (re-dated on reschedule),
`attempts`, `last_error`, `message_id`. One row per match guarantees
exactly-once-per-schedule reminders (verified in fixture tests).

### `games`
Map-by-map results per series: `game_number`, `map_name`, scores,
`winner_team_id`, `started/finished/forfeited`.

### `player_stats`
Per game/team/player: agent, kills, deaths, assists (`killAssistsGiven`),
headshots/damage only if the provider supplies them (not in OA schema —
see api_configuration.md), first-kill flag, rounds played. ACS/KAST/Rating
are never stored or invented.

### `ingest_runs`
Discovery run log (started/finished, ok, detail) — powers
`/vct status` "Last discovery".

### `delivery_log`
Append-only audit of discoveries, publishes, edits, reminders, polls,
errors (match-scoped where applicable).

## Persistence notes

- Reminders and match history live in the DB, so restarts lose nothing and
  the poll loop re-derives due work each minute.
- Historical `finished` rows are never deleted by sync; cancellation only
  touches `upcoming/postponed` rows absent from two complete syncs.
- Backup = file copy of `data/vct_tracker.sqlite3` (+`-wal`/`-shm` when hot).
