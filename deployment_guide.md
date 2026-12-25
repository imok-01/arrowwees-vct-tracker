# Deployment Guide — VCT Live Centre

## Topology

GitHub (`imok-01/arrowwees-vct-tracker@main`) → FadeHost free bot hosting
(`arrowwees-vct-tracker`) → Discord gateway (guild `1582701893808029729`).
No auto-deploy on push (free plan): a manual **Redeploy** in FadeHost is
part of every release.

## First-time / recreate checklist

1. Push repo to GitHub (private or public; FadeHost clones via GitHub App or URL).
2. FadeHost → Bots → Host a bot → Discord bot → from repository.
   - Name: `arrowwees-vct-tracker`
   - Discord bot token: paste into the token field (stored encrypted as `DISCORD_TOKEN`).
   - Plan: Free.
3. Environment variables (Settings → Environment variables):
   `GRID_API_KEY`, `DISCORD_GUILD_ID=1582701893808029729`,
   `VCT_CHANNEL_ID=1586000521301590141`, the five `VCT_*_ALERTS_ROLE_ID`s,
   optional `VCT_DISCOVERY_DAYS=45`, `VCT_DISCOVERY_BACK_DAYS=21` (90 used
   temporarily 2026-12-25 for historical backfill).
4. Deploy. Console must show: dependencies installed, `python main.py`,
   Gateway connected, "Synced /vct commands", "VCT Tracker online".
5. In Discord `#bot-commands`: `/vct status`, `/vct admin sync`.
6. In `#vct-live-centre`: `/vct admin setup-alerts` posts the role panel
   (already done 2026-12-25; do not re-post duplicates — check channel first).

## Release procedure (existing deployment)

1. Local: branch or direct `main` commits; compile-check
   (`python -m compileall vct_bot main.py`); run fixture tests.
2. Commit + push. Record previous production commit for rollback note.
3. FadeHost Overview → Redeploy (pull latest). Watch console to "online".
4. Post-deploy verification in Discord: `/vct status`, `/vct upcoming`,
   `/vct admin sync`; confirm counts/error fields sane.
5. Update `production_test_report.md` + changelog with the new commit.

## Commit history of record

| Commit | Production? | Note |
|---|---|---|
| `bd0e7b0` | superseded | Initial VCT Live Centre bot |
| `73fac20` | superseded | Fix GRID discovery date types (String vars) + `.env.example` |
| `c2ddedd` | superseded | 45d/21d discovery window; silent past-match backfill; status/schedule text |
| `38d7460` | **running 2026-12-25** | Accept ISO string timestamps in formatters (fixed `/vct upcoming` crash) |
| `810a39f` | pushed, not deployed | Drop OA-absent Series State fields (headshots/damageDealt/damageTaken) |
| `ba9f184` | pushed, not deployed | Backfill retries `postponed` rows too |

Redeploy `ba9f184` as soon as the free daily deploy quota resets, then
verify Series State success via backfill (see real_api_test_results.md).
