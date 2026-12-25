from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import discord
from discord import app_commands
from discord.ext import tasks

from .competitions import clean_event_name
from .config import Settings
from .database import Database
from .models import MatchRecord, iso, utc_now
from .render import (
    ButtonSpec,
    RenderedCard,
    clean_format,
    discord_time,
    fmt_ist,
    fmt_utc,
    format_status,
    render_alerts_panel,
    render_match_card,
    render_reminder,
    render_scorecard,
)
from .service import VCTService

logger = logging.getLogger(__name__)


def _embed(card: RenderedCard) -> discord.Embed:
    return discord.Embed.from_dict(card.embeds[0]) if card.embeds else discord.Embed()


def _style(name: str) -> discord.ButtonStyle:
    return {
        "primary": discord.ButtonStyle.primary,
        "secondary": discord.ButtonStyle.secondary,
        "success": discord.ButtonStyle.success,
        "danger": discord.ButtonStyle.danger,
        "link": discord.ButtonStyle.link,
    }.get(name, discord.ButtonStyle.secondary)


class MatchCardView(discord.ui.View):
    """Persistent main-card button view. One match = one persistent message."""

    def __init__(self, bot: "VCTBot", card: RenderedCard):
        super().__init__(timeout=None)
        for spec in card.buttons:
            if spec.url:
                self.add_item(discord.ui.Button(label=spec.label, url=spec.url, style=discord.ButtonStyle.link))
            elif spec.custom_id:
                button = discord.ui.Button(
                    label=spec.label,
                    custom_id=spec.custom_id,
                    style=_style(spec.style),
                    disabled=spec.disabled,
                )
                button.callback = self._scorecard_callback  # type: ignore[method-assign]
                self.add_item(button)

    async def _scorecard_callback(self, interaction: discord.Interaction) -> None:
        custom_id = interaction.data.get("custom_id", "") if interaction.data else ""
        match_id = custom_id.split(":")[-1]
        await interaction.client.show_scorecard(interaction, match_id)  # type: ignore[attr-defined]


class LinkOnlyView(discord.ui.View):
    def __init__(self, card: RenderedCard):
        super().__init__(timeout=None)
        for spec in card.buttons:
            if spec.url:
                self.add_item(discord.ui.Button(label=spec.label, url=spec.url, style=discord.ButtonStyle.link))


class MapSelect(discord.ui.Select):
    def __init__(self, view: "ScorecardView", options: list[dict[str, str]], selected: int | None):
        opts = [
            discord.SelectOption(label=o["label"][:100], value=o["value"], default=(selected is not None and o["value"] == str(selected)))
            for o in options[:25]
        ]
        super().__init__(placeholder="Select a map", min_values=1, max_values=1, options=opts, custom_id=f"vct:mapselect:{view.match_id}")
        self.scorecard_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.scorecard_view.show(interaction, page="map", game_number=int(self.values[0]))


class ScorecardView(discord.ui.View):
    """Ephemeral, interactive scorecard. Buttons and map select work for any map."""

    def __init__(self, bot: "VCTBot", match: MatchRecord, *, game_number: int | None = None, page: str = "map"):
        super().__init__(timeout=300)
        self.bot = bot
        self.match = match
        self.page = page
        self.game_number = game_number
        card = render_scorecard(match, game_number=game_number, page=page)
        if card.select_options:
            self.add_item(MapSelect(self, card.select_options, game_number))
        for spec in card.buttons:
            if spec.url:
                self.add_item(discord.ui.Button(label=spec.label, url=spec.url, style=discord.ButtonStyle.link))
            elif spec.custom_id:
                button = discord.ui.Button(label=spec.label, custom_id=spec.custom_id, style=_style(spec.style), disabled=spec.disabled)
                button.callback = self._dynamic_callback  # type: ignore[method-assign]
                self.add_item(button)

    async def _dynamic_callback(self, interaction: discord.Interaction) -> None:
        custom_id = interaction.data.get("custom_id", "") if interaction.data else ""
        parts = custom_id.split(":")
        if len(parts) >= 3 and parts[1] == "mapnav":
            await self.show(interaction, page="map", game_number=int(parts[3]))
        elif len(parts) >= 2 and parts[1] == "summary":
            await self.show(interaction, page="summary", game_number=None)
        elif len(parts) >= 2 and parts[1] == "score":
            await self.show(interaction, page="map", game_number=None)

    async def show(self, interaction: discord.Interaction, *, page: str, game_number: int | None) -> None:
        self.page = page
        self.game_number = game_number
        fresh = self.bot.db.load_match(self.match.id)
        if not fresh:
            await interaction.response.send_message("Match record not found.", ephemeral=True)
            return
        self.match = fresh
        card = render_scorecard(fresh, game_number=game_number, page=page)
        self.clear_items()
        if card.select_options:
            self.add_item(MapSelect(self, card.select_options, game_number))
        for spec in card.buttons:
            if spec.url:
                self.add_item(discord.ui.Button(label=spec.label, url=spec.url, style=discord.ButtonStyle.link))
            elif spec.custom_id:
                button = discord.ui.Button(label=spec.label, custom_id=spec.custom_id, style=_style(spec.style), disabled=spec.disabled)
                button.callback = self._dynamic_callback  # type: ignore[method-assign]
                self.add_item(button)
        await interaction.response.edit_message(embed=_embed(card), view=self)


class AlertsView(discord.ui.View):
    """Persistent self-selectable roles panel. No roles are assigned automatically."""

    def __init__(self, bot: "VCTBot"):
        super().__init__(timeout=None)
        for key, label in (
            ("all", "🔔 VCT Match Alerts"),
            ("americas", "VCT Americas Alerts"),
            ("emea", "VCT EMEA Alerts"),
            ("pacific", "VCT Pacific Alerts"),
            ("china", "VCT China Alerts"),
        ):
            b = discord.ui.Button(label=label, custom_id=f"vct:alerts:{key}", style=discord.ButtonStyle.primary if key == "all" else discord.ButtonStyle.secondary)
            b.callback = self._callback  # type: ignore[method-assign]
            self.add_item(b)

    async def _callback(self, interaction: discord.Interaction) -> None:
        await interaction.client.handle_alert_toggle(interaction)  # type: ignore[attr-defined]


class VCTBot(discord.Client):
    def __init__(self, settings: Settings, db: Database, service: VCTService):
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.settings = settings
        self.db = db
        self.service = service
        self.guild_obj = discord.Object(id=settings.guild_id)
        self.tree = app_commands.CommandTree(self)
        self._build_commands()
        self._poll_task = tasks.loop(seconds=max(15, settings.poll_interval_seconds))(self._poll_once)
        self._discovery_task = tasks.loop(seconds=max(60, settings.discovery_interval_seconds))(self._discover_once)

    # ---- notifier adapter ------------------------------------------------
    def target_channel(self, match: MatchRecord | None = None) -> discord.TextChannel | None:
        channel_id = None
        if match is not None:
            channel_id = match.channel_id
        if not channel_id:
            channel_id = self.db.get_setting("target_channel_id") or self.settings.channel_id
        if not channel_id:
            return None
        channel = self.get_channel(int(channel_id))
        return channel if isinstance(channel, discord.TextChannel) else None

    async def upsert_card(self, match: MatchRecord, card: RenderedCard) -> tuple[int | None, int | None]:
        channel = self.target_channel(match)
        if channel is None:
            raise RuntimeError("VCT target channel is not configured or not visible to the bot")
        embed = _embed(card)
        view = MatchCardView(self, card) if card.buttons else None
        if match.message_id:
            partial = channel.get_partial_message(match.message_id)
            try:
                await partial.edit(embed=embed, view=view)
                return channel.id, match.message_id
            except discord.NotFound:
                # Keep the record alive: recreate the persistent message if an
                # admin manually deleted it. Completed records are normally never deleted.
                pass
        msg = await channel.send(embed=embed, view=view)
        return channel.id, msg.id

    async def send_reminder(self, match: MatchRecord, card: RenderedCard) -> int | None:
        channel = self.target_channel(match)
        if channel is None:
            raise RuntimeError("VCT target channel is not configured")
        view = LinkOnlyView(card) if card.buttons else None
        # Only the configured VCT alert role may be pinged. Never allow @everyone or user pings.
        allowed = discord.AllowedMentions(roles=True, users=False, everyone=False)
        msg = await channel.send(content=card.content or None, embed=_embed(card), view=view, allowed_mentions=allowed)
        return msg.id

    # ---- alert role self-selection --------------------------------------
    def _alert_role_id(self, key: str) -> int | None:
        if key == "all":
            return self.db.get_setting("alerts_role_id") or self.settings.alerts_role_id
        roles = self.db.get_setting("regional_alert_role_ids") or self.settings.regional_alert_roles or {}
        val = roles.get(key.capitalize())
        return int(val) if val else None

    async def handle_alert_toggle(self, interaction: discord.Interaction) -> None:
        if not isinstance(interaction.user, discord.Member) or interaction.guild is None:
            await interaction.response.send_message("This only works inside the server.", ephemeral=True)
            return
        custom_id = interaction.data.get("custom_id", "") if interaction.data else ""
        key = custom_id.split(":")[-1]
        role_id = self._alert_role_id(key)
        if not role_id:
            await interaction.response.send_message("That alert role is not configured yet. Ask an administrator to run `/vct admin setup-alerts`.", ephemeral=True)
            return
        role = interaction.guild.get_role(int(role_id))
        if role is None:
            await interaction.response.send_message("That alert role no longer exists. Ask an administrator to fix the role setting.", ephemeral=True)
            return
        me = interaction.guild.me
        if me is None or role.position >= me.top_role.position:
            await interaction.response.send_message("I cannot manage that role because it is above my bot role. Ask an administrator to move my role higher.", ephemeral=True)
            return
        try:
            if role in interaction.user.roles:
                await interaction.user.remove_roles(role, reason="VCT alerts self-unsubscribe")
                await interaction.response.send_message(f"Unsubscribed from **{role.name}**.", ephemeral=True)
            else:
                await interaction.user.add_roles(role, reason="VCT alerts self-subscribe")
                await interaction.response.send_message(f"Subscribed to **{role.name}**.", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("I do not have permission to manage that alert role.", ephemeral=True)

    # ---- scorecards ------------------------------------------------------
    async def show_scorecard(self, interaction: discord.Interaction, match_id: str, *, game_number: int | None = None, page: str = "map") -> None:
        match = self.db.load_match(match_id)
        if not match:
            await interaction.response.send_message("Match not found.", ephemeral=True)
            return
        card = render_scorecard(match, game_number=game_number, page=page)
        view = ScorecardView(self, match, game_number=game_number, page=page)
        await interaction.response.send_message(embed=_embed(card), view=view, ephemeral=True)

    # ---- loops / lifecycle ----------------------------------------------
    async def setup_hook(self) -> None:
        # Re-register persistent buttons for existing match messages and alerts panel.
        for row in self.db.list_match_rows(limit=500):
            if not row.get("message_id"):
                continue
            match = self.db.load_match(row["id"])
            if not match:
                continue
            card = render_match_card(match, None, self.settings, self.service.streams)
            if card.buttons:
                self.add_view(MatchCardView(self, card), message_id=int(row["message_id"]))
        panel_id = self.db.get_setting("alerts_panel_message_id")
        if panel_id:
            self.add_view(AlertsView(self), message_id=int(panel_id))
        try:
            await self.tree.sync(guild=self.guild_obj)
            logger.info("Synced /vct commands to guild %s", self.settings.guild_id)
        except Exception:
            logger.exception("Command sync failed")
        if self.service.grid is not None:
            self._discovery_task.start()
            self._poll_task.start()
        else:
            logger.warning("GRID_API_KEY is missing. Scheduled discovery and polling are not started.")

    async def on_ready(self) -> None:
        logger.info("VCT Tracker online as %s", self.user)
        if self.service.grid is not None and not self._discovery_task.is_running():
            await self._discover_once()

    async def _discover_once(self) -> None:
        try:
            report = await self.service.sync_schedule()
            logger.info("Discovery: %s", report.as_dict())
        except Exception:
            logger.exception("Discovery loop failed")

    async def _poll_once(self) -> None:
        try:
            result = await self.service.poll_active()
            reminders = await self.service.send_due_reminders()
            logger.info("Poll: %s reminders: %s", result, reminders)
        except Exception:
            logger.exception("Poll loop failed")

    # ---- slash commands --------------------------------------------------
    def _build_commands(self) -> None:
        vct = app_commands.Group(name="vct", description="ArrowWee's VCT Live Centre")
        self.vct_group = vct

        @vct.command(name="live", description="Show live major VCT matches")
        async def live(interaction: discord.Interaction):
            blocks = self.db.list_match_rows(statuses=("live",), limit=8)
            if not blocks:
                await interaction.response.send_message("No live approved major VCT matches right now.", ephemeral=True)
                return
            lines = []
            for row in blocks:
                lines.append(
                    f"🔴 **{clean_event_name(row['event_name'])}** — "
                    f"{row['team1_name']} {row['series1']} - {row['series2']} {row['team2_name']}"
                    + (f" · Map {row['current_map']} ({row['current_map1']}-{row['current_map2']})" if row.get("current_map") else "")
                )
            embed = discord.Embed(title="🔴 LIVE — VCT Live Centre", description="\n\n".join(lines), color=0xE0464B)
            embed.set_footer(text="Data: GRID Open Access · about 5 minutes delay")
            await interaction.response.send_message(embed=embed, ephemeral=True)

        @vct.command(name="upcoming", description="Show the next scheduled major VCT matches")
        async def upcoming(interaction: discord.Interaction):
            rows = self.db.list_match_rows(statuses=("upcoming",), limit=8)
            if not rows:
                await interaction.response.send_message("No upcoming approved major VCT matches are stored yet.", ephemeral=True)
                return
            lines = []
            for row in rows:
                dt = row["scheduled_at"]
                lines.append(f"**{clean_event_name(row['event_name'])}**\n{row['team1_name']} vs {row['team2_name']} · {fmt_ist(dt)} · {fmt_utc(dt)}")
            embed = discord.Embed(title="📅 UPCOMING — VCT Live Centre", description="\n\n".join(lines), color=0x3B82F6)
            await interaction.response.send_message(embed=embed, ephemeral=True)

        @vct.command(name="results", description="Show recently completed major VCT matches")
        async def results(interaction: discord.Interaction):
            rows = self.db.recent_results(limit=8)
            if not rows:
                await interaction.response.send_message("No completed matches are stored yet.", ephemeral=True)
                return
            lines = [
                f"**{clean_event_name(r['event_name'])}** — {r['team1_name']} {r['series1']}-{r['series2']} {r['team2_name']}"
                for r in rows
            ]
            embed = discord.Embed(title="✅ RECENT RESULTS — VCT Live Centre", description="\n\n".join(lines), color=0xD4A017)
            await interaction.response.send_message(embed=embed, ephemeral=True)

        @vct.command(name="team", description="Show a team's upcoming matches and latest results")
        @app_commands.describe(team="Team name or short name, for example LOUD")
        async def team(interaction: discord.Interaction, team: str):
            rows = self.db.matches_for_team(team, limit=12)
            if not rows:
                await interaction.response.send_message("No stored major VCT matches for that team.", ephemeral=True)
                return
            lines = [
                f"**{format_status(r['status'])}** · {clean_event_name(r['event_name'])}\n{r['team1_name']} vs {r['team2_name']} · {fmt_utc(r['scheduled_at'])} · {r['series1']}-{r['series2']}"
                for r in rows
            ]
            embed = discord.Embed(title=f"🔎 {team} — VCT matches", description="\n\n".join(lines)[:4000], color=0xE0464B)
            await interaction.response.send_message(embed=embed, ephemeral=True)

        @vct.command(name="match", description="Show a match and its interactive scorecard")
        @app_commands.describe(match_id="GRID series ID (stored in the match record)")
        async def match_cmd(interaction: discord.Interaction, match_id: str):
            await self.show_scorecard(interaction, match_id.strip())

        @vct.command(name="schedule", description="Show upcoming fixtures for approved major VCT events")
        async def schedule(interaction: discord.Interaction):
            rows = self.db.list_match_rows(statuses=("upcoming",), limit=20)
            if not rows:
                await interaction.response.send_message("No upcoming approved major VCT fixtures are stored in the current discovery window yet. GRID discovery runs automatically every 15 minutes; use /vct admin sync to run it now after a filter or window change.", ephemeral=True)
                return
            by_event: dict[str, list[dict[str, Any]]] = {}
            for row in rows:
                by_event.setdefault(row["event_name"], []).append(row)
            lines = []
            for event, items in by_event.items():
                lines.append(f"**{clean_event_name(event)}**")
                for r in items[:6]:
                    lines.append(f"• {r['team1_name']} vs {r['team2_name']} — {discord_time(datetime.fromisoformat(r['scheduled_at']), 'F')}")
            embed = discord.Embed(title="🗓 VCT SCHEDULE", description="\n".join(lines)[:4000], color=0x3B82F6)
            await interaction.response.send_message(embed=embed, ephemeral=True)

        @vct.command(name="status", description="Show data connection, freshness and stored match status")
        async def status(interaction: discord.Interaction):
            st = await self.service.get_status()
            active = st["active"]
            lines = [
                f"**GRID API configured:** {'yes' if st['grid_configured'] else 'no (set GRID_API_KEY)'}",
                f"**Last Central Data success:** {st['last_central_success'] or 'never'}",
                f"**Last Series State success:** {st['last_series_success'] or 'never'}",
                f"**Series State access:** {'working' if st['last_series_success'] else 'never succeeded yet - live scorecards need a successful Series State fetch'}",
                f"**Last discovery:** {((st.get('last_discovery') or {}).get('finished_at') or 'never')} ({'ok' if ((st.get('last_discovery') or {}).get('ok')) else 'no successful run recorded'})",
                f"**Last error:** {st['last_error'] or 'none'}",
                f"**Data delay:** about {st['data_delay_minutes']} minutes (Open Access)",
                f"**Stored matches:** upcoming {active['upcoming']} · live {active['live']} · finished {active['finished']} · postponed {active['postponed']} · cancelled {active['cancelled']}",
                f"**Live matches with stale data:** {st['stale_live']}",
            ]
            embed = discord.Embed(title="🩺 VCT TRACKER STATUS", description="\n".join(lines), color=0xE0464B)
            await interaction.response.send_message(embed=embed, ephemeral=True)

        admin = app_commands.Group(name="admin", description="VCT tracker administrator commands", default_permissions=discord.Permissions(manage_guild=True))
        vct.add_command(admin)

        async def require_admin(interaction: discord.Interaction) -> bool:
            perms = interaction.user.guild_permissions if hasattr(interaction.user, "guild_permissions") else None
            if perms is None or not (perms.manage_guild or perms.administrator):
                await interaction.response.send_message("You need Manage Server permission for this command.", ephemeral=True)
                return False
            return True

        @admin.command(name="set-channel", description="Set the VCT Live Centre channel")
        async def set_channel(interaction: discord.Interaction, channel: discord.TextChannel):
            if not await require_admin(interaction):
                return
            self.db.set_setting("target_channel_id", channel.id)
            await interaction.response.send_message(f"VCT target channel set to {channel.mention}.", ephemeral=True)

        @admin.command(name="set-alerts-role", description="Set the main VCT Match Alerts role")
        async def set_alerts_role(interaction: discord.Interaction, role: discord.Role, region: str = "all"):
            if not await require_admin(interaction):
                return
            region = region.strip().lower()
            if region == "all":
                self.db.set_setting("alerts_role_id", role.id)
            elif region in {"americas", "emea", "pacific", "china"}:
                roles = self.db.get_setting("regional_alert_role_ids") or dict(self.settings.regional_alert_roles)
                roles[region.capitalize()] = role.id
                self.db.set_setting("regional_alert_role_ids", roles)
            else:
                await interaction.response.send_message("Region must be all, americas, emea, pacific or china.", ephemeral=True)
                return
            await interaction.response.send_message(f"Alert role saved for **{region}**: {role.mention}", ephemeral=True)

        @admin.command(name="allow-event", description="Allow a tournament name pattern that the filter misses")
        async def allow_event(interaction: discord.Interaction, tournament_name: str):
            if not await require_admin(interaction):
                return
            self.service.allow_event(tournament_name)
            await interaction.response.send_message(f"Allowlisted tournament name: `{tournament_name}`. Run `/vct admin sync` to refresh.", ephemeral=True)

        @admin.command(name="block-event", description="Block a tournament name from the VCT feed")
        async def block_event(interaction: discord.Interaction, tournament_name: str):
            if not await require_admin(interaction):
                return
            self.service.block_event(tournament_name)
            await interaction.response.send_message(f"Blocked tournament name: `{tournament_name}`.", ephemeral=True)

        @admin.command(name="set-vlr", description="Save an admin-verified VLR.gg match page URL")
        @app_commands.describe(match_id="GRID series ID", url="Exact verified VLR.gg match page URL")
        async def set_vlr(interaction: discord.Interaction, match_id: str, url: str):
            if not await require_admin(interaction):
                return
            ok, message = self.service.set_vlr_url(match_id.strip(), url.strip())
            await interaction.response.send_message(message, ephemeral=True)

        @admin.command(name="cancel", description="Mark a match as cancelled and skip its reminder")
        async def cancel_cmd(interaction: discord.Interaction, match_id: str, reason: str = "Cancelled by admin"):
            if not await require_admin(interaction):
                return
            ok = self.service.cancel_match(match_id.strip(), reason)
            await interaction.response.send_message("Match marked cancelled." if ok else "Match not found.", ephemeral=True)

        @admin.command(name="setup-alerts", description="Post the self-selectable VCT alerts role panel")
        async def setup_alerts(interaction: discord.Interaction):
            if not await require_admin(interaction):
                return
            await interaction.response.defer(ephemeral=True)
            role_ids = {
                "all": self.db.get_setting("alerts_role_id") or self.settings.alerts_role_id,
                "Americas": (self.db.get_setting("regional_alert_role_ids") or self.settings.regional_alert_roles or {}).get("Americas"),
                "EMEA": (self.db.get_setting("regional_alert_role_ids") or self.settings.regional_alert_roles or {}).get("EMEA"),
                "Pacific": (self.db.get_setting("regional_alert_role_ids") or self.settings.regional_alert_roles or {}).get("Pacific"),
                "China": (self.db.get_setting("regional_alert_role_ids") or self.settings.regional_alert_roles or {}).get("China"),
            }
            channel = self.target_channel()
            if channel is None:
                await interaction.followup.send("Set the target channel first with `/vct admin set-channel`.", ephemeral=True)
                return
            card = render_alerts_panel(role_ids)
            panel_id = self.db.get_setting("alerts_panel_message_id")
            msg = None
            if panel_id:
                try:
                    msg = channel.get_partial_message(int(panel_id))
                    await msg.edit(embed=_embed(card), view=AlertsView(self))
                except discord.NotFound:
                    msg = None
            if msg is None:
                msg = await channel.send(embed=_embed(card), view=AlertsView(self))
            self.db.set_setting("alerts_panel_message_id", msg.id)
            await interaction.followup.send(f"Alerts panel is ready in {channel.mention}.", ephemeral=True)

        @admin.command(name="sync", description="Run official VCT schedule discovery now")
        async def sync_cmd(interaction: discord.Interaction):
            if not await require_admin(interaction):
                return
            await interaction.response.defer(ephemeral=True)
            report = await self.service.sync_schedule()
            await interaction.followup.send(f"Sync: {report.as_dict()}", ephemeral=True)

        @admin.command(name="poll", description="Poll active match states now")
        async def poll_cmd(interaction: discord.Interaction):
            if not await require_admin(interaction):
                return
            await interaction.response.defer(ephemeral=True)
            result = await self.service.poll_active()
            reminders = await self.service.send_due_reminders()
            await interaction.followup.send(f"Poll: {result} · Reminders: {reminders}", ephemeral=True)

        self.tree.add_command(vct, guild=self.guild_obj)
