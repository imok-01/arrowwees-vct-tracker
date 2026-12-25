# Production Setup — ArrowWee's VCT Live Centre

Last verified: 2026-12-25 (production Discord + FadeHost panel + GitHub).

## Running service

- FadeHost app: `arrowwees-vct-tracker` (free plan, 1 bot account limit).
- Panel: https://laplace.fadehost.com → Bots → arrowwees-vct-tracker.
- Status: **Running**, memory ~16/256 MB, disk ~37 MB / 3 GB.
- Source: `imok-01/arrowwees-vct-tracker`, branch `main`.
- Deployed (production) commit: `38d7460` ("Accept ISO string timestamps in time formatters"), deployed 2026-12-25.
- Latest pushed commit: `ba9f184` — **not yet deployed** (free-plan daily deploys exhausted 2026-12-25; redeploy on quota reset).
- Start command (auto-detected): `python main.py`. Python 3.13, discord.py 2.7.1.
- Gateway: connected (console: "VCT Tracker online as ArrowWee's VCT Tracker#9736", shard connected).
- Slash commands synced to guild `1582701893808029729` at startup.

## Environment variables present on FadeHost (names only)

`DISCORD_TOKEN`, `DISCORD_GUILD_ID`, `VCT_CHANNEL_ID`, `VCT_ALERTS_ROLE_ID`,
`VCT_AMERICAS_ALERTS_ROLE_ID`, `VCT_EMEA_ALERTS_ROLE_ID`,
`VCT_PACIFIC_ALERTS_ROLE_ID`, `VCT_CHINA_ALERTS_ROLE_ID`, `GRID_API_KEY`,
`VCT_DISCOVERY_BACK_DAYS=90` (set 2026-12-25 to enable historical backfill;
code default is 21).

Values are masked in the panel; never copy them into docs, tickets, or chat.

## Discord side

- Channel: `#vct-live-centre` (ID `1586000521301590141`), in the VALORANT category.
- Alert panel posted 2026-12-25 19:42 IST with five self-select buttons:
  VCT Match Alerts `1586000506696769667`, Americas `1586000509012021288`,
  EMEA `1586000511461761034`, Pacific `1586000513885806602`,
  China `1586000516989718589`.
- Button toggle verified live both ways (subscribe + unsubscribe Pacific;
  state restored). Roles are never auto-assigned.
- No bot has Administrator (unchanged server rule).

## Loops (from console evidence)

- Poll + reminders every 60 s (`Poll: {'polled': 0, 'errors': 0} reminders: {'due': 0, ...}` when idle).
- Discovery every 15 min; on-ready discovery at startup.
- Discovery window (code defaults): now−21d … now+45d; production env back window widened to 90d on 2026-12-25.

## Database

- SQLite at `data/vct_tracker.sqlite3` in the FadeHost app filesystem
  (WAL files present while running). Survived the `73fac20` → `c2ddedd` → `38d7460` redeploys.
- Stored matches at last verified status: upcoming 34 (before 90d widening),
  then 62 approved in window after widening (2026 Champions Sep/Oct + Jan/Feb 2027).
- **Residual risk:** `VCT_DB_PATH` is not set on FadeHost, so the DB lives in the
  deploy workspace rather than an explicit persistent volume path. It has survived
  redeploys so far; back it up before any risky redeploy (see recovery_procedures.md).
