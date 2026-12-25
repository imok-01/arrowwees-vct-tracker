from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from .competitions import clean_event_name
from .config import Settings, load_json
from .models import GameState, MatchRecord, PlayerStat, SeriesState, iso, parse_dt, utc_now

IST = timezone(timedelta(hours=5, minutes=30))
VCT_RED = 0xE0464B
LIVE_RED = 0xE0464B
UPCOMING_BLUE = 0x3B82F6
FINAL_GOLD = 0xD4A017
STALE_AMBER = 0xF59E0B
DISCORD_DESC_LIMIT = 4000


@dataclass
class ButtonSpec:
    label: str
    custom_id: str | None = None
    url: str | None = None
    style: str = "secondary"  # primary|secondary|success|danger|link
    disabled: bool = False


@dataclass
class RenderedCard:
    content: str = ""
    embeds: list[dict[str, Any]] = field(default_factory=list)
    buttons: list[ButtonSpec] = field(default_factory=list)
    select_options: list[dict[str, str]] = field(default_factory=list)
    hash: str = ""


def _coerce_dt(dt: datetime | str) -> datetime | None:
    # DB rows carry ISO strings; MatchRecord fields carry datetimes. Accept both.
    return parse_dt(dt)


def _unix(dt: datetime | str) -> int:
    d = _coerce_dt(dt)
    if d is None:
        raise ValueError(f"Invalid datetime value: {dt!r}")
    return int(d.astimezone(timezone.utc).timestamp())


def fmt_utc(dt: datetime | str) -> str:
    d = _coerce_dt(dt)
    return d.astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC") if d else str(dt)


def fmt_ist(dt: datetime | str) -> str:
    d = _coerce_dt(dt)
    return d.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST") if d else str(dt)


def fmt_duration(seconds: int | None) -> str | None:
    if seconds is None or seconds <= 0:
        return None
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def discord_time(dt: datetime | str, style: str = "F") -> str:
    return f"<t:{_unix(dt)}:{style}>"


def format_status(status: str) -> str:
    return {
        "upcoming": "UPCOMING",
        "live": "LIVE",
        "finished": "FINAL RESULT",
        "postponed": "POSTPONED",
        "cancelled": "CANCELLED",
    }.get(status, status.upper())


def clean_format(match: MatchRecord) -> str:
    if match.format_short:
        return match.format_short.upper()
    if match.format_name:
        return match.format_name.upper()
    return "FORMAT UNAVAILABLE"


def official_stream(match: MatchRecord, streams: dict[str, Any], *, phase: str) -> tuple[str | None, str]:
    """Return (url, label). Never invent a match URL.

    A GRID series stream URL is preferred. Otherwise use the verified official
    regional/global channel listing. If no verified link exists, return none.
    """
    label = {
        "upcoming": "📺 OFFICIAL BROADCAST",
        "live": "📺 WATCH LIVE",
        "finished": "📺 OFFICIAL REPLAY",
    }.get(phase, "📺 OFFICIAL BROADCAST")
    if match.stream_url and match.stream_url.startswith(("https://", "http://")):
        return match.stream_url, label
    region_cfg = (streams.get("regions") or {}).get(match.region) or {}
    if phase == "finished":
        url = region_cfg.get("youtube") or (streams.get("regions") or {}).get("International", {}).get("youtube")
    else:
        url = region_cfg.get("twitch") or region_cfg.get("youtube")
        if not url:
            intl = (streams.get("regions") or {}).get("International", {})
            url = intl.get("twitch") or intl.get("youtube")
    return (url, label) if url else (None, label)


def _guild_id() -> str:
    try:
        return str(load_json("guild.json").get("guild_id") or "@me")
    except Exception:
        return "@me"


def _match_url(match: MatchRecord) -> str | None:
    guild = _guild_id()
    if match.channel_id and match.message_id:
        return f"https://discord.com/channels/{guild}/{match.channel_id}/{match.message_id}"
    if match.channel_id:
        return f"https://discord.com/channels/{guild}/{match.channel_id}"
    return None


def _channel_url(match: MatchRecord) -> str | None:
    if match.channel_id:
        return f"https://discord.com/channels/{_guild_id()}/{match.channel_id}"
    return None


def _data_line(match: MatchRecord, settings: Settings, now: datetime) -> str:
    delay = settings.data_delay_minutes
    updated = match.data_updated_at or match.last_success_at
    if match.stale:
        last = updated.astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC") if updated else "unknown"
        return f"⚠ **LIVE DATA DELAYED**\nLast successful update: {last}"
    when = discord_time(updated, "R") if updated else "not yet received"
    return f"Data source: Riot Games Open Access powered by GRID · delay about {delay} min · updated {when}"


def _team_name(team_id: str, match: MatchRecord) -> str:
    if team_id and team_id == match.team1.id:
        return match.team1.name
    if team_id and team_id == match.team2.id:
        return match.team2.name
    return "Unknown"


def _map_summary(match: MatchRecord) -> list[str]:
    lines: list[str] = []
    for g in match.games:
        if g.started and not g.finished:
            lines.append(f"**MAP {g.number} — {g.map_name.upper()}**\nLIVE — {g.team1_score} - {g.team2_score}")
        elif g.started or g.finished or g.team1_score or g.team2_score:
            lines.append(f"**MAP {g.number} — {g.map_name.upper()}**\n{match.team1.name} {g.team1_score} - {g.team2_score} {match.team2.name}")
        else:
            lines.append(f"**MAP {g.number} — {g.map_name.upper()}**\nNot started")
    return lines


def _match_hash(match: MatchRecord, state: SeriesState | None, now: datetime) -> str:
    payload: dict[str, Any] = {
        "id": match.id, "status": match.status, "scheduled": iso(match.scheduled_at),
        "series": [match.series1, match.series2], "map": [match.current_map, match.current_map1, match.current_map2],
        "stale": match.stale, "updated": iso(match.data_updated_at),
        "teams": [match.team1.name, match.team2.name], "event": match.event_name,
        "format": [match.format_name, match.format_short], "stream": match.stream_url,
        "vlr": match.vlr_url,
        "games": [
            {"n": g.number, "map": g.map_name, "s": [g.team1_score, g.team2_score], "started": g.started, "finished": g.finished, "winner": g.winner_team_id}
            for g in match.games
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def render_match_card(match: MatchRecord, state: SeriesState | None, settings: Settings, streams: dict[str, Any] | None = None, *, now: datetime | None = None) -> RenderedCard:
    now = now or utc_now()
    streams = streams or load_json("streams.json")
    event = clean_event_name(match.event_name, match.event_name).upper()
    status = match.status
    color = {"upcoming": UPCOMING_BLUE, "live": LIVE_RED, "finished": FINAL_GOLD}.get(status, VCT_RED)
    if match.stale:
        color = STALE_AMBER
    embed: dict[str, Any] = {"color": color, "footer": {"text": f"ArrowWee's VCT Live Centre · {status.upper()}"}}
    buttons: list[ButtonSpec] = []
    select_options: list[dict[str, str]] = []

    if status == "upcoming" or status == "postponed" or status == "cancelled":
        embed["title"] = f"🏆 VCT {event}"
        if status == "postponed":
            countdown_line = "⏳ **STARTS IN:** Time to be confirmed"
        elif status == "cancelled":
            countdown_line = "⏳ **STARTS IN:** Match cancelled"
        else:
            countdown_line = f"⏳ **STARTS IN:** {discord_time(match.scheduled_at, 'R')}"
        embed["description"] = (
            f"🌍 **REGION:** {match.region.upper()}\n"
            f"🎮 **FORMAT:** {clean_format(match)}\n\n"
            f"🔵 **{match.team1.name}**\n**VS**\n🔴 **{match.team2.name}**\n\n"
            f"📅 **MATCH DATE:** {fmt_utc(match.scheduled_at).split(',')[0]}\n"
            f"🕒 **START TIME:**\nIST: {fmt_ist(match.scheduled_at)}\nUTC: {fmt_utc(match.scheduled_at)}\n"
            f"Local: {discord_time(match.scheduled_at, 'F')}\n\n"
            f"📍 **STATUS:** {format_status(status)}\n"
            f"{countdown_line}\n\n"
            f"{_data_line(match, settings, now)}"
        )
        embed["fields"] = []
        buttons.append(ButtonSpec("📊 FULL SCORECARD", custom_id=f"vct:score:{match.id}", style="primary"))
        stream_url, stream_label = official_stream(match, streams, phase="upcoming")
        if stream_url:
            buttons.append(ButtonSpec(stream_label, url=stream_url, style="link"))
        if match.vlr_verified and match.vlr_url:
            buttons.append(ButtonSpec("🔎 VLR MATCH PAGE", url=match.vlr_url, style="link"))
    elif status == "live":
        embed["title"] = f"< LIVE MATCH >\n🏆 VCT {event}"
        lead = ""
        if match.series1 != match.series2:
            leader = match.team1.name if match.series1 > match.series2 else match.team2.name
            lead = f"{leader} leads {max(match.series1, match.series2)}-{min(match.series1, match.series2)}."
        elif match.series1 or match.series2:
            lead = f"Series tied {match.series1}-{match.series2}."
        elif state and state.started and not state.finished:
            lead = "Series in progress."
        desc_parts = [
            f"🌍 **REGION:** {match.region.upper()} · 🎮 **FORMAT:** {clean_format(match)}",
            f"🔵 **{match.team1.name} {match.series1}**\n🔴 **{match.team2.name} {match.series2}**",
        ]
        if match.current_map:
            desc_parts.append(
                f"**MAP {max(1, len([g for g in match.games if g.started or g.finished]))} — {match.current_map.upper()}**\n"
                f"**CURRENT MAP SCORE:** {match.team1.name} {match.current_map1} — {match.current_map2} {match.team2.name}"
            )
        if match.games:
            desc_parts.append("**MAP SUMMARY:**\n" + "\n".join(_map_summary(match)))
        if lead:
            desc_parts.append(f"**SERIES PROGRESS:** {lead}")
        desc_parts.append(f"**DATA STATUS:** {_data_line(match, settings, now)}")
        desc = "\n\n".join(desc_parts)
        embed["description"] = desc[:DISCORD_DESC_LIMIT]
        embed["fields"] = []
        buttons.append(ButtonSpec("📊 FULL SCORECARD", custom_id=f"vct:score:{match.id}", style="primary"))
        stream_url, stream_label = official_stream(match, streams, phase="live")
        if stream_url:
            buttons.append(ButtonSpec(stream_label, url=stream_url, style="link"))
        if match.vlr_verified and match.vlr_url:
            buttons.append(ButtonSpec("🔎 VLR MATCH PAGE", url=match.vlr_url, style="link"))
    else:  # finished
        embed["title"] = f"< FINAL RESULT >\n🏆 VCT {event}"
        winner = _team_name(match.winner_team_id or "", match)
        map_lines = "\n".join(
            f"**{g.map_name.upper()}** — {g.team1_score}:{g.team2_score}"
            for g in match.games if g.started or g.finished or g.team1_score or g.team2_score
        ) or "Map results: Data unavailable"
        embed["description"] = (
            f"🌍 **REGION:** {match.region.upper()} · 🎮 **FORMAT:** {clean_format(match)}\n\n"
            f"🔵 **{match.team1.name} {match.series1}**\n🔴 **{match.team2.name} {match.series2}**\n\n"
            f"**WINNER: {winner if match.winner_team_id else 'Data unavailable'}**\n\n"
            f"**MAP RESULTS:**\n{map_lines}\n\n"
            f"**SERIES RESULT:** {winner} wins {match.series1}-{match.series2}.\n"
            f"📊 Full player scorecards are available with the button below.\n\n"
            f"{_data_line(match, settings, now)}"
        )
        embed["fields"] = []
        buttons.append(ButtonSpec("📊 FULL SCORECARD", custom_id=f"vct:score:{match.id}", style="primary"))
        if match.vlr_verified and match.vlr_url:
            buttons.append(ButtonSpec("🔎 VLR MATCH PAGE", url=match.vlr_url, style="link"))
        stream_url, stream_label = official_stream(match, streams, phase="finished")
        if stream_url:
            buttons.append(ButtonSpec("📺 OFFICIAL REPLAY", url=stream_url, style="link"))

    for g in match.games:
        select_options.append({"label": f"Map {g.number} — {g.map_name}", "value": str(g.number)})
    card = RenderedCard(content="", embeds=[embed], buttons=buttons, select_options=select_options)
    card.hash = _match_hash(match, state, now)
    return card


def render_reminder(match: MatchRecord, settings: Settings, *, role_id: int | None, streams: dict[str, Any] | None = None, now: datetime | None = None) -> RenderedCard:
    now = now or utc_now()
    streams = streams or load_json("streams.json")
    event = clean_event_name(match.event_name, match.event_name).upper()
    mention = f"<@&{role_id}>" if role_id else ""
    embed = {
        "color": VCT_RED,
        "title": f"🔔 MATCH STARTS IN {settings.reminder_minutes} MINUTES!",
        "description": (
            f"🏆 **VCT {event}**\n\n"
            f"**{match.team1.name} VS {match.team2.name}**\n"
            f"🌍 **REGION:** {match.region.upper()}\n"
            f"🕒 **START:** {discord_time(match.scheduled_at, 'F')} · IST: {fmt_ist(match.scheduled_at)} · UTC: {fmt_utc(match.scheduled_at)}\n"
            f"🎮 **FORMAT:** {clean_format(match)}\n\n"
            f"Get ready for the match!"
        ),
        "footer": {"text": "ArrowWee's VCT Live Centre · 15-minute match alert"},
    }
    buttons: list[ButtonSpec] = []
    link = _match_url(match)
    if link:
        buttons.append(ButtonSpec("📊 VIEW MATCH", url=link, style="link"))
    stream_url, _ = official_stream(match, streams, phase="live" if match.status == "live" else "upcoming")
    if stream_url:
        buttons.append(ButtonSpec("📺 WATCH LIVE", url=stream_url, style="link"))
    card = RenderedCard(content=mention, embeds=[embed], buttons=buttons)
    card.hash = hashlib.sha256((str(match.id) + iso(match.scheduled_at or match.scheduled_at)).encode()).hexdigest()
    return card


def _player_table(players: list[PlayerStat], team_name: str, rounds: int = 0) -> str:
    rows = [p for p in players if p.team_name == team_name] or [p for p in players if p.team_id and p.team_id == next((x.team_id for x in players if x.team_name == team_name), "")]
    if not rows:
        return f"**{team_name.upper()}**\nPlayer statistics unavailable from GRID for this map."
    kills = sum(p.kills for p in rows)
    deaths = sum(p.deaths for p in rows)
    assists = sum(p.assists for p in rows)
    headshots = sum(p.headshots for p in rows)
    damage = sum(p.damage_dealt for p in rows)
    damage_taken = sum(p.damage_taken for p in rows)
    first_kills = sum(1 for p in rows if p.first_kill)
    team_hs = round(headshots / kills * 100.0, 1) if kills > 0 and headshots > 0 else None
    lines = [
        f"**{team_name.upper()}** · K/D/A {kills}/{deaths}/{assists} · DMG {damage} · DT {'—' if damage_taken <= 0 else damage_taken} · HS% {'—' if team_hs is None else f'{team_hs:.1f}%'} · FK {first_kills}",
        "| Player | Agent | K | D | A | ADR | HS% | DT | FK |",
        "|---|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for p in rows:
        agent = p.agent or "—"
        adr = "—" if p.adr is None else f"{p.adr:.1f}"
        hs = "—" if p.hs_percent is None else f"{p.hs_percent:.0f}%"
        dt = "—" if p.damage_taken <= 0 else str(p.damage_taken)
        fk = "★" if p.first_kill else "—"
        name = p.name.replace("|", " ")[:24]
        lines.append(f"| {name} | {agent.replace('|', ' ')} | {p.kills} | {p.deaths} | {p.assists} | {adr} | {hs} | {dt} | {fk} |")
    return "\n".join(lines)


def _series_totals(match: MatchRecord, team_name: str) -> dict[str, Any]:
    totals = {
        "kills": 0, "deaths": 0, "assists": 0, "headshots": 0,
        "damage": 0, "damage_taken": 0, "first_kills": 0, "rounds": 0,
    }
    # Rounds are a map property; do not add them once per player.
    totals["rounds"] = sum(g.team1_score + g.team2_score for g in match.games)
    for g in match.games:
        for p in g.players:
            if p.team_name == team_name:
                totals["kills"] += p.kills
                totals["deaths"] += p.deaths
                totals["assists"] += p.assists
                totals["headshots"] += p.headshots
                totals["damage"] += p.damage_dealt
                totals["damage_taken"] += p.damage_taken
                totals["first_kills"] += 1 if p.first_kill else 0
    return totals


def render_scorecard(match: MatchRecord, *, game_number: int | None = None, page: str = "map", have_channel_id: int | None = None) -> RenderedCard:
    """Render an ephemeral interactive scorecard.

    Only stats actually supplied by GRID are shown. GRID Open Access does not
    expose ACS, KAST or a rating value; those are shown as unavailable.
    """
    event = clean_event_name(match.event_name, match.event_name).upper()
    games = match.games
    if not games:
        embed = {
            "color": VCT_RED,
            "title": f"📊 VCT {event} — SCORECARD",
            "description": f"**{match.team1.name} vs {match.team2.name}**\n\nNo map data is available yet. The scorecard will populate when GRID publishes game data (about 5 minutes delay).",
        }
        card = RenderedCard(embeds=[embed], buttons=[ButtonSpec("↩ BACK TO MATCH", url=_match_url(match) or _channel_url(match), style="link")])
        card.hash = hashlib.sha256(f"{match.id}:none".encode()).hexdigest()
        return card
    if page == "summary":
        winner = _team_name(match.winner_team_id or "", match) if match.winner_team_id else "Data unavailable"
        series_duration = fmt_duration(match.series_duration_seconds)
        lines = [
            f"🏆 **VCT {event}**",
            f"🌍 **REGION:** {match.region.upper()} · 🎮 **FORMAT:** {clean_format(match)}",
            f"**{match.team1.name} {match.series1} — {match.series2} {match.team2.name}**",
            f"**WINNER:** {winner}",
        ]
        if series_duration:
            lines.append(f"**DURATION:** {series_duration}")
        lines.extend(["", "**MAP RESULTS:**"])
        for g in games:
            state = "LIVE" if g.started and not g.finished else ("FINAL" if g.finished else "NOT STARTED")
            game_duration = fmt_duration(g.duration_seconds)
            suffix = f" · {game_duration}" if game_duration else ""
            lines.append(f"Map {g.number} — {g.map_name}: {g.team1_score}-{g.team2_score} ({state}{suffix})")
        for team_name in (match.team1.name, match.team2.name):
            t = _series_totals(match, team_name)
            hs = round(t["headshots"] / t["kills"] * 100, 1) if t["kills"] and t["headshots"] else None
            lines.append(
                f"\n**{team_name.upper()} SERIES TOTALS**\n"
                f"K {t['kills']} · D {t['deaths']} · A {t['assists']} · DMG {t['damage']} · DT {t['damage_taken']} · HS% {'—' if hs is None else f'{hs:.1f}%'} · FK {t['first_kills']}"
            )
        lines.append("\nADR = damage dealt / rounds. DT = damage taken. HS% = headshots / kills. FK = first kill of map. ACS, KAST and Rating are not provided by GRID Open Access; no values are invented.")
        embed = {"color": VCT_RED, "title": f"📊 VCT {event} — SERIES SUMMARY", "description": "\n".join(lines)[:DISCORD_DESC_LIMIT]}
        card = RenderedCard(
            embeds=[embed],
            buttons=[
                ButtonSpec("📄 VIEW MAP SCORECARD", custom_id=f"vct:score:{match.id}", style="primary"),
                ButtonSpec("↩ BACK TO MATCH", url=_match_url(match) or _channel_url(match), style="link"),
            ],
            select_options=[{"label": f"Map {g.number} — {g.map_name}", "value": str(g.number)} for g in games],
        )
        card.hash = hashlib.sha256(f"{match.id}:summary".encode()).hexdigest()
        return card

    # Map page
    selected = 1
    if game_number is not None:
        selected = next((g.number for g in games if g.number == game_number), games[0].number)
    else:
        current = next((g.number for g in games if g.started and not g.finished), games[-1].number if match.status == "finished" else games[0].number)
        selected = current
    game = next((g for g in games if g.number == selected), games[0])
    players = game.players
    game_state = "LIVE" if game.started and not game.finished else ("FINAL" if game.finished else "NOT STARTED")
    map_duration = fmt_duration(game.duration_seconds)
    rounds = game.team1_score + game.team2_score
    lines = [
        f"🏆 **VCT {event}**",
        f"🌍 **REGION:** {match.region.upper()} · 🎮 **FORMAT:** {clean_format(match)}",
        f"**MAP {game.number} — {game.map_name.upper()}** · {game_state}" + (f" · {map_duration}" if map_duration else ""),
        f"**{match.team1.name} {game.team1_score} — {game.team2_score} {match.team2.name}**",
        "",
        _player_table(players, match.team1.name, rounds),
        "",
        _player_table(players, match.team2.name, rounds),
        "",
        "ADR = damage dealt / rounds. DT = damage taken. HS% = headshots / kills. FK = first kill of map. ACS, KAST and Rating are not provided by GRID Open Access; no values are invented.",
    ]
    embed = {"color": VCT_RED, "title": f"📊 VCT {event} — MAP {game.number} SCORECARD", "description": "\n".join(lines)[:DISCORD_DESC_LIMIT]}
    buttons: list[ButtonSpec] = [
        ButtonSpec("◀ PREVIOUS MAP", custom_id=f"vct:mapnav:{match.id}:{max(1, selected - 1)}", style="secondary", disabled=selected <= 1),
        ButtonSpec("NEXT MAP ▶", custom_id=f"vct:mapnav:{match.id}:{min(len(games), selected + 1)}", style="secondary", disabled=selected >= len(games)),
        ButtonSpec("📈 SERIES SUMMARY", custom_id=f"vct:summary:{match.id}", style="secondary"),
        ButtonSpec("↩ BACK TO MATCH", url=_match_url(match) or _channel_url(match), style="link"),
    ]
    if match.vlr_verified and match.vlr_url:
        buttons.append(ButtonSpec("🔎 VLR MATCH PAGE", url=match.vlr_url, style="link"))
    card = RenderedCard(
        embeds=[embed],
        buttons=buttons,
        select_options=[{"label": f"Map {g.number} — {g.map_name}", "value": str(g.number)} for g in games],
    )
    card.hash = hashlib.sha256(f"{match.id}:map:{game.number}:{game.team1_score}:{game.team2_score}:{len(players)}".encode()).hexdigest()
    return card


def render_alerts_panel(roles: dict[str, int | None]) -> RenderedCard:
    embed = {
        "color": VCT_RED,
        "title": "🔔 VCT MATCH ALERTS",
        "description": (
            "Choose the alerts you want. You will get a ping **15 minutes before** each approved major VCT match.\n\n"
            "• **VCT Match Alerts** — all major VCT matches\n"
            "• **VCT Americas Alerts** — Americas matches\n"
            "• **VCT EMEA Alerts** — EMEA matches\n"
            "• **VCT Pacific Alerts** — Pacific matches\n"
            "• **VCT China Alerts** — China matches\n\n"
            "Click a button to subscribe or unsubscribe. Alerts are optional and are never given automatically."
        ),
        "footer": {"text": "ArrowWee's VCT Live Centre · self-selectable roles"},
    }
    buttons = [ButtonSpec("🔔 VCT Match Alerts", custom_id="vct:alerts:all", style="primary")]
    for key, label in (("Americas", "VCT Americas Alerts"), ("EMEA", "VCT EMEA Alerts"), ("Pacific", "VCT Pacific Alerts"), ("China", "VCT China Alerts")):
        if roles.get(key):
            buttons.append(ButtonSpec(label, custom_id=f"vct:alerts:{key.lower()}", style="secondary"))
    return RenderedCard(embeds=[embed], buttons=buttons)
