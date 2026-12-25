from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).isoformat() if dt else None


def parse_duration_seconds(value: Any) -> int | None:
    """Convert GRID ISO-8601 durations like PT51M55.385S to whole seconds."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return max(0, int(round(value)))
    text = str(value).strip()
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?)?", text)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400
        + int(hours or 0) * 3600
        + int(minutes or 0) * 60
        + float(seconds or 0)
    )
    return max(0, int(round(total)))


@dataclass
class Team:
    id: str
    name: str
    short: str = ""
    logo_url: str | None = None
    score: int = 0
    won: bool = False
    side: str | None = None


@dataclass
class PlayerStat:
    player_id: str
    name: str
    team_id: str
    team_name: str
    agent: str | None = None
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    headshots: int = 0
    damage_dealt: int = 0
    damage_taken: int = 0
    first_kill: bool | None = None
    rounds_played: int = 0

    @property
    def adr(self) -> float | None:
        if self.rounds_played <= 0 or self.damage_dealt <= 0:
            return None
        return round(self.damage_dealt / self.rounds_played, 1)

    @property
    def hs_percent(self) -> float | None:
        if self.kills <= 0 or self.headshots <= 0:
            return None
        return round((self.headshots / self.kills) * 100.0, 1)

    @property
    def kd(self) -> float | None:
        if self.deaths <= 0:
            return None
        return round(self.kills / self.deaths, 2)


@dataclass
class GameState:
    number: int
    map_name: str
    team1_score: int = 0
    team2_score: int = 0
    winner_team_id: str | None = None
    started: bool = False
    finished: bool = False
    players: list[PlayerStat] = field(default_factory=list)
    game_id: str | None = None
    duration_seconds: int | None = None


@dataclass
class SeriesState:
    match_id: str
    format: str = ""
    started: bool = False
    finished: bool = False
    forfeited: bool = False
    valid: bool = True
    updated_at: datetime | None = None
    started_at: datetime | None = None
    duration_seconds: int | None = None
    teams: list[Team] = field(default_factory=list)
    games: list[GameState] = field(default_factory=list)

    @property
    def team1(self) -> Team | None:
        return self.teams[0] if self.teams else None

    @property
    def team2(self) -> Team | None:
        return self.teams[1] if len(self.teams) > 1 else None

    @property
    def current_game(self) -> GameState | None:
        if not self.games:
            return None
        for game in self.games:
            if game.started and not game.finished:
                return game
        if self.finished:
            return self.games[-1]
        # GRID can have a not-yet-started next map in the list.
        for game in self.games:
            if game.started or game.team1_score or game.team2_score:
                return game
        return self.games[0]

    @property
    def winner_team_id(self) -> str | None:
        if not self.finished:
            return None
        for team in self.teams:
            if team.won:
                return team.id
        if len(self.teams) == 2 and self.teams[0].score != self.teams[1].score:
            return max(self.teams, key=lambda t: t.score).id
        return None


@dataclass
class MatchRecord:
    id: str
    event_id: str
    tournament_name: str
    event_name: str
    region: str
    taxonomy: str
    title_name: str
    scheduled_at: datetime
    format_name: str = ""
    format_short: str = ""
    team1: Team = field(default_factory=lambda: Team("", "TBD"))
    team2: Team = field(default_factory=lambda: Team("", "TBD"))
    stream_url: str | None = None
    vlr_url: str | None = None
    vlr_verified: bool = False
    status: str = "upcoming"  # upcoming | live | finished | postponed | cancelled
    series1: int = 0
    series2: int = 0
    current_map: str | None = None
    current_map1: int = 0
    current_map2: int = 0
    winner_team_id: str | None = None
    channel_id: int | None = None
    message_id: int | None = None
    reminder_due_at: datetime | None = None
    reminder_sent_at: datetime | None = None
    reminder_status: str = "pending"
    data_updated_at: datetime | None = None
    series_duration_seconds: int | None = None
    last_success_at: datetime | None = None
    last_fetch_at: datetime | None = None
    stale: bool = False
    render_hash: str | None = None
    missing_syncs: int = 0
    games: list[GameState] = field(default_factory=list)


def team_from_central(team_node: dict[str, Any] | None) -> Team:
    node = team_node or {}
    base = node.get("baseInfo") or node.get("base") or node
    return Team(
        id=str(base.get("id") or ""),
        name=str(base.get("name") or "TBD"),
        short=str(base.get("nameShortened") or base.get("short") or ""),
        logo_url=base.get("logoUrl") or base.get("logo_url"),
    )


def match_from_central_node(node: dict[str, Any]) -> MatchRecord:
    tournament = node.get("tournament") or {}
    title = node.get("title") or {}
    teams_raw = node.get("teams") or []
    team1 = team_from_central(teams_raw[0]) if len(teams_raw) > 0 else Team("", "TBD")
    team2 = team_from_central(teams_raw[1]) if len(teams_raw) > 1 else Team("", "TBD")
    fmt = node.get("format") or {}
    streams = node.get("streams") or []
    stream_url = None
    for stream in streams:
        url = (stream or {}).get("url")
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            stream_url = url
            break
    scheduled = parse_dt(node.get("startTimeScheduled"))
    if scheduled is None:
        raise ValueError("Series has no valid startTimeScheduled")
    return MatchRecord(
        id=str(node.get("id")),
        event_id=str(tournament.get("id") or ""),
        tournament_name=str(tournament.get("name") or ""),
        event_name=str(tournament.get("nameShortened") or tournament.get("name") or "VCT Event"),
        region="Unknown",
        taxonomy="VCT",
        title_name=str(title.get("name") or title.get("nameShortened") or "VALORANT"),
        scheduled_at=scheduled,
        format_name=str(fmt.get("name") or ""),
        format_short=str(fmt.get("nameShortened") or ""),
        team1=team1,
        team2=team2,
        stream_url=stream_url,
        data_updated_at=parse_dt(node.get("updatedAt")),
    )


def state_from_grid(payload: dict[str, Any], match_id: str) -> SeriesState:
    data = payload.get("data", payload)
    raw = data.get("seriesState") if isinstance(data, dict) else None
    if not raw:
        raise ValueError("seriesState missing")
    teams = [
        Team(
            id=str(t.get("id") or ""),
            name=str(t.get("name") or "TBD"),
            score=int(t.get("score") or 0),
            won=bool(t.get("won")),
        )
        for t in (raw.get("teams") or [])
    ]
    games: list[GameState] = []
    for idx, raw_game in enumerate(raw.get("games") or [], start=1):
        number = int(raw_game.get("sequenceNumber") or idx)
        map_name = str((raw_game.get("map") or {}).get("name") or f"Map {number}")
        game_teams = raw_game.get("teams") or []
        t1 = game_teams[0] if len(game_teams) > 0 else {}
        t2 = game_teams[1] if len(game_teams) > 1 else {}
        score1 = int(t1.get("score") or 0)
        score2 = int(t2.get("score") or 0)
        rounds = max(score1 + score2, 0)
        winner = None
        for t in (t1, t2):
            if t.get("won"):
                winner = str(t.get("id") or "")
                break
        players: list[PlayerStat] = []
        for raw_team in (t1, t2):
            team_id = str(raw_team.get("id") or "")
            team_name = str(raw_team.get("name") or "")
            for pl in raw_team.get("players") or []:
                char = pl.get("character")
                agent = char.get("name") if isinstance(char, dict) else (str(char) if char else None)
                players.append(
                    PlayerStat(
                        player_id=str(pl.get("id") or ""),
                        name=str(pl.get("name") or "Unknown"),
                        team_id=team_id,
                        team_name=team_name,
                        agent=agent,
                        kills=int(pl.get("kills") or 0),
                        deaths=int(pl.get("deaths") or 0),
                        assists=int(pl.get("killAssistsGiven") or 0),
                        headshots=int(pl.get("headshots") or 0),
                        damage_dealt=int(pl.get("damageDealt") or 0),
                        damage_taken=int(pl.get("damageTaken") or 0),
                        first_kill=pl.get("firstKill") if isinstance(pl.get("firstKill"), bool) else None,
                        rounds_played=rounds,
                    )
                )
        games.append(
            GameState(
                number=number,
                map_name=map_name,
                team1_score=score1,
                team2_score=score2,
                winner_team_id=winner,
                started=bool(raw_game.get("started")),
                finished=bool(raw_game.get("finished")),
                players=players,
                game_id=str(raw_game.get("id") or ""),
                duration_seconds=parse_duration_seconds(raw_game.get("duration")),
            )
        )
    return SeriesState(
        match_id=match_id,
        format=str(raw.get("format") or ""),
        started=bool(raw.get("started")),
        finished=bool(raw.get("finished")),
        forfeited=bool(raw.get("forfeited")),
        valid=bool(raw.get("valid", True)),
        updated_at=parse_dt(raw.get("updatedAt")),
        started_at=parse_dt(raw.get("startedAt")),
        duration_seconds=parse_duration_seconds(raw.get("duration")),
        teams=teams,
        games=games,
    )
