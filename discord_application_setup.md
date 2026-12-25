# Discord Application Setup — ArrowWee's VCT Tracker

Last verified: 2026-12-25 (live guild `1582701893808029729` "ArrowWee's").

## Application / bot identity

- Bot user: **ArrowWee's VCT Tracker** (shown as APP in Discord; console:
  "VCT Tracker online as ArrowWee's VCT Tracker#9736").
- Token lives only in FadeHost env (`DISCORD_TOKEN`) and local `.env` if used.
  FadeHost also exposes it as `DISCORD_BOT_TOKEN`/`BOT_TOKEN`/`TOKEN` aliases.
- No Administrator permission (server-wide rule for all bots, unchanged).

## Guild configuration in repo (`config/guild.json`)

- Guild ID: `1582701893808029729`
- Live centre channel: `1586000521301590141` (#vct-live-centre)
- Category: `1583204433582358630`
- Alert roles (self-selectable only):
  - VCT Match Alerts `1586000506696769667`
  - VCT Americas Alerts `1586000509012021288`
  - VCT EMEA Alerts `1586000511461761034`
  - VCT Pacific Alerts `1586000513885806602`
  - VCT China Alerts `1586000516989718589`

## Intents / gateway

- Uses discord.py 2.7.1 gateway (message content not required for slash
  commands; PyNaCl/davey warnings in console are voice-only and irrelevant).
- Slash commands are guild-synced at startup
  ("Synced /vct commands to guild 1582701893808029729").

## Command surface (verified live 2026-12-25 via Discord autocomplete)

User: `status`, `live`, `upcoming`, `results`, `schedule`, `team`, `match`.
Admin (Manage Server): `admin sync`, `admin poll`, `admin set-channel`,
`admin set-alerts-role`, `admin setup-alerts`, `admin allow-event`,
`admin block-event`, `admin cancel`, `admin set-vlr`.

## Panel message

- `#vct-live-centre` contains exactly one alerts panel (posted by the bot
  2026-12-25 19:42 IST) with five toggle buttons. Subscribe/unsubscribe
  tested live (Pacific): ephemeral confirmations, roles never auto-assigned.
- Persistent views are re-registered on startup for the panel and for any
  match message with a stored `message_id` (`setup_hook`), so buttons keep
  working across restarts.

## Permissions the bot needs in #vct-live-centre

View channel, Send Messages, Embed Links, Add Reactions (panel replies),
Read Message History. Role management only via its own alert roles through
the panel buttons (bot role hierarchy must stay above the alert roles;
never grant Administrator to enable this).
