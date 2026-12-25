from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .models import (
    GameState,
    MatchRecord,
    PlayerStat,
    SeriesState,
    Team,
    iso,
    parse_dt,
    utc_now,
)

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS matches (
  id TEXT PRIMARY KEY,
  event_id TEXT NOT NULL DEFAULT '',
  tournament_name TEXT NOT NULL DEFAULT '',
  event_name TEXT NOT NULL DEFAULT '',
  title_name TEXT NOT NULL DEFAULT 'VALORANT',
  region TEXT NOT NULL DEFAULT 'Unknown',
  taxonomy TEXT NOT NULL DEFAULT 'VCT',
  scheduled_at TEXT NOT NULL,
  format_name TEXT NOT NULL DEFAULT '',
  format_short TEXT NOT NULL DEFAULT '',
  team1_id TEXT NOT NULL DEFAULT '',
  team1_name TEXT NOT NULL DEFAULT 'TBD',
  team1_short TEXT NOT NULL DEFAULT '',
  team1_logo TEXT,
  team2_id TEXT NOT NULL DEFAULT '',
  team2_name TEXT NOT NULL DEFAULT 'TBD',
  team2_short TEXT NOT NULL DEFAULT '',
  team2_logo TEXT,
  status TEXT NOT NULL DEFAULT 'upcoming',
  series1 INTEGER NOT NULL DEFAULT 0,
  series2 INTEGER NOT NULL DEFAULT 0,
  current_map TEXT,
  current_map1 INTEGER NOT NULL DEFAULT 0,
  current_map2 INTEGER NOT NULL DEFAULT 0,
  winner_team_id TEXT,
  stream_url TEXT,
  vlr_url TEXT,
  vlr_verified INTEGER NOT NULL DEFAULT 0,
  channel_id INTEGER,
  message_id INTEGER,
  reminder_sent_at TEXT,
  data_updated_at TEXT,
  last_success_at TEXT,
  last_fetch_at TEXT,
  stale INTEGER NOT NULL DEFAULT 0,
  render_hash TEXT,
  missing_syncs INTEGER NOT NULL DEFAULT 0,
  live_started_at TEXT,
  finished_at TEXT,
  series_duration_seconds INTEGER,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reminders (
  match_id TEXT PRIMARY KEY REFERENCES matches(id) ON DELETE CASCADE,
  due_at TEXT NOT NULL,
  scheduled_at TEXT NOT NULL,
  sent_at TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  message_id TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS games (
  match_id TEXT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
  game_number INTEGER NOT NULL,
  game_id TEXT,
  map_name TEXT NOT NULL,
  team1_score INTEGER NOT NULL DEFAULT 0,
  team2_score INTEGER NOT NULL DEFAULT 0,
  winner_team_id TEXT,
  started INTEGER NOT NULL DEFAULT 0,
  finished INTEGER NOT NULL DEFAULT 0,
  duration_seconds INTEGER,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (match_id, game_number)
);

CREATE TABLE IF NOT EXISTS player_stats (
  match_id TEXT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
  game_number INTEGER NOT NULL,
  player_id TEXT NOT NULL,
  name TEXT NOT NULL,
  team_id TEXT NOT NULL DEFAULT '',
  team_name TEXT NOT NULL DEFAULT '',
  agent TEXT,
  kills INTEGER NOT NULL DEFAULT 0,
  deaths INTEGER NOT NULL DEFAULT 0,
  assists INTEGER NOT NULL DEFAULT 0,
  headshots INTEGER NOT NULL DEFAULT 0,
  damage_dealt INTEGER NOT NULL DEFAULT 0,
  damage_taken INTEGER NOT NULL DEFAULT 0,
  first_kill INTEGER,
  rounds_played INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (match_id, game_number, player_id)
);

CREATE TABLE IF NOT EXISTS delivery_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  match_id TEXT,
  action TEXT NOT NULL,
  status TEXT NOT NULL,
  detail TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingest_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_type TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  ok INTEGER NOT NULL DEFAULT 0,
  detail TEXT
);
"""

MATCH_FIELDS = {
    "event_id", "tournament_name", "event_name", "title_name", "region", "taxonomy",
    "scheduled_at", "format_name", "format_short",
    "team1_id", "team1_name", "team1_short", "team1_logo",
    "team2_id", "team2_name", "team2_short", "team2_logo",
    "status", "series1", "series2", "current_map", "current_map1", "current_map2",
    "winner_team_id", "stream_url", "vlr_url", "vlr_verified",
    "channel_id", "message_id", "reminder_sent_at", "data_updated_at",
    "last_success_at", "last_fetch_at", "stale", "render_hash", "missing_syncs",
    "live_started_at", "finished_at", "updated_at", "series_duration_seconds",
}


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.executescript(SCHEMA)
            self._migrate()
            self.conn.commit()

    def _migrate(self) -> None:
        """Add columns introduced after the first deployed schema."""
        additions = (
            ("matches", "series_duration_seconds", "INTEGER"),
            ("games", "duration_seconds", "INTEGER"),
            ("player_stats", "damage_taken", "INTEGER NOT NULL DEFAULT 0"),
        )
        for table, column, definition in additions:
            columns = {row[1] for row in self.conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if column not in columns:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def _execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.conn.execute(sql, tuple(params))
            self.conn.commit()
            return cur

    def _fetchone(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        with self._lock:
            row = self.conn.execute(sql, tuple(params)).fetchone()
            return dict(row) if row else None

    def _fetchall(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    # ---- settings ---------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._fetchone("SELECT value FROM settings WHERE key=?", (key,))
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return row["value"]

    def set_setting(self, key: str, value: Any) -> None:
        self._execute(
            "INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, json.dumps(value), iso(utc_now())),
        )

    # ---- match rows -------------------------------------------------------
    def get_match_row(self, match_id: str) -> dict[str, Any] | None:
        return self._fetchone("SELECT * FROM matches WHERE id=?", (str(match_id),))

    def insert_match(self, match: MatchRecord, *, region: str, taxonomy: str) -> None:
        now = iso(utc_now())
        self._execute(
            """
            INSERT INTO matches(
              id,event_id,tournament_name,event_name,title_name,region,taxonomy,scheduled_at,
              format_name,format_short,team1_id,team1_name,team1_short,team1_logo,
              team2_id,team2_name,team2_short,team2_logo,stream_url,data_updated_at,created_at,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                str(match.id), match.event_id, match.tournament_name, match.event_name,
                match.title_name, region, taxonomy, iso(match.scheduled_at), match.format_name,
                match.format_short, match.team1.id, match.team1.name, match.team1.short,
                match.team1.logo_url, match.team2.id, match.team2.name, match.team2.short,
                match.team2.logo_url, match.stream_url, iso(match.data_updated_at), now, now,
            ),
        )

    def update_match(self, match_id: str, **fields: Any) -> None:
        filtered = {k: v for k, v in fields.items() if k in MATCH_FIELDS}
        if not filtered:
            return
        for key in ("scheduled_at", "reminder_sent_at", "data_updated_at", "last_success_at", "last_fetch_at", "live_started_at", "finished_at"):
            if key in filtered and isinstance(filtered[key], datetime):
                filtered[key] = iso(filtered[key])
        filtered["updated_at"] = iso(utc_now())
        cols = ", ".join(f"{k}=?" for k in filtered)
        params = list(filtered.values()) + [str(match_id)]
        self._execute(f"UPDATE matches SET {cols} WHERE id=?", params)

    def list_match_rows(self, *, statuses: tuple[str, ...] | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if statuses:
            marks = ",".join("?" for _ in statuses)
            return self._fetchall(
                f"SELECT * FROM matches WHERE status IN ({marks}) ORDER BY scheduled_at ASC LIMIT ?",
                (*statuses, limit),
            )
        return self._fetchall("SELECT * FROM matches ORDER BY scheduled_at DESC LIMIT ?", (limit,))

    def recent_results(self, limit: int = 10) -> list[dict[str, Any]]:
        return self._fetchall(
            "SELECT * FROM matches WHERE status='finished' ORDER BY scheduled_at DESC LIMIT ?",
            (limit,),
        )

    def matches_for_team(self, team_query: str, limit: int = 20) -> list[dict[str, Any]]:
        q = f"%{team_query.lower()}%"
        return self._fetchall(
            "SELECT * FROM matches WHERE lower(team1_name) LIKE ? OR lower(team2_name) LIKE ? "
            "OR lower(team1_short) LIKE ? OR lower(team2_short) LIKE ? "
            "ORDER BY scheduled_at DESC LIMIT ?",
            (q, q, q, q, limit),
        )

    # ---- series state persistence ----------------------------------------
    def save_series_state(self, state: SeriesState, *, match: MatchRecord | None = None) -> None:
        now = iso(utc_now())
        t1 = state.team1
        t2 = state.team2
        if t1 is not None and t2 is not None:
            self.update_match(
                state.match_id,
                series1=t1.score if t1.score or state.started else 0,
                series2=t2.score if t2.score or state.started else 0,
                current_map=(state.current_game.map_name if state.current_game else None),
                current_map1=(state.current_game.team1_score if state.current_game else 0),
                current_map2=(state.current_game.team2_score if state.current_game else 0),
                winner_team_id=state.winner_team_id,
                series_duration_seconds=state.duration_seconds,
            )
        self._execute("DELETE FROM games WHERE match_id=?", (state.match_id,))
        self._execute("DELETE FROM player_stats WHERE match_id=?", (state.match_id,))
        for game in state.games:
            self._execute(
                "INSERT OR REPLACE INTO games(match_id,game_number,game_id,map_name,team1_score,team2_score,winner_team_id,started,finished,duration_seconds,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    state.match_id, game.number, game.game_id, game.map_name, game.team1_score,
                    game.team2_score, game.winner_team_id, int(game.started), int(game.finished),
                    game.duration_seconds, now,
                ),
            )
            for p in game.players:
                self._execute(
                    "INSERT OR REPLACE INTO player_stats(match_id,game_number,player_id,name,team_id,team_name,agent,kills,deaths,assists,headshots,damage_dealt,damage_taken,first_kill,rounds_played,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        state.match_id, game.number, p.player_id, p.name, p.team_id, p.team_name,
                        p.agent, p.kills, p.deaths, p.assists, p.headshots, p.damage_dealt,
                        p.damage_taken, None if p.first_kill is None else int(p.first_kill),
                        p.rounds_played, now,
                    ),
                )

    def get_games(self, match_id: str) -> list[dict[str, Any]]:
        return self._fetchall("SELECT * FROM games WHERE match_id=? ORDER BY game_number ASC", (str(match_id),))

    def get_players(self, match_id: str, game_number: int) -> list[dict[str, Any]]:
        return self._fetchall(
            "SELECT * FROM player_stats WHERE match_id=? AND game_number=? ORDER BY team_id ASC, kills DESC, deaths ASC",
            (str(match_id), int(game_number)),
        )

    def load_match(self, match_id: str) -> MatchRecord | None:
        row = self.get_match_row(match_id)
        if not row:
            return None
        return self._row_to_match(row)

    def _row_to_match(self, row: dict[str, Any]) -> MatchRecord:
        games = []
        for g in self.get_games(row["id"]):
            players = [
                PlayerStat(
                    player_id=p["player_id"], name=p["name"], team_id=p["team_id"],
                    team_name=p["team_name"], agent=p.get("agent"), kills=p["kills"],
                    deaths=p["deaths"], assists=p["assists"], headshots=p["headshots"],
                    damage_dealt=p["damage_dealt"], damage_taken=int(p.get("damage_taken") or 0),
                    first_kill=(None if p.get("first_kill") is None else bool(p["first_kill"])),
                    rounds_played=p["rounds_played"],
                )
                for p in self.get_players(row["id"], g["game_number"])
            ]
            games.append(
                GameState(
                    number=g["game_number"], map_name=g["map_name"],
                    team1_score=g["team1_score"], team2_score=g["team2_score"],
                    winner_team_id=g.get("winner_team_id"), started=bool(g["started"]),
                    finished=bool(g["finished"]), players=players, game_id=g.get("game_id"),
                    duration_seconds=g.get("duration_seconds"),
                )
            )
        scheduled = parse_dt(row["scheduled_at"]) or utc_now()
        match = MatchRecord(
            id=row["id"], event_id=row["event_id"], tournament_name=row["tournament_name"],
            event_name=row["event_name"], region=row["region"], taxonomy=row["taxonomy"],
            title_name=row["title_name"], scheduled_at=scheduled,
            format_name=row["format_name"], format_short=row["format_short"],
            team1=Team(row["team1_id"], row["team1_name"], row["team1_short"], row.get("team1_logo")),
            team2=Team(row["team2_id"], row["team2_name"], row["team2_short"], row.get("team2_logo")),
            stream_url=row.get("stream_url"), vlr_url=row.get("vlr_url"),
            vlr_verified=bool(row.get("vlr_verified")), status=row["status"],
            series1=row["series1"], series2=row["series2"], current_map=row.get("current_map"),
            current_map1=row["current_map1"], current_map2=row["current_map2"],
            winner_team_id=row.get("winner_team_id"), channel_id=row.get("channel_id"),
            message_id=row.get("message_id"),
            reminder_due_at=None, reminder_sent_at=parse_dt(row.get("reminder_sent_at")),
            reminder_status="pending", data_updated_at=parse_dt(row.get("data_updated_at")),
            series_duration_seconds=row.get("series_duration_seconds"),
            last_success_at=parse_dt(row.get("last_success_at")),
            last_fetch_at=parse_dt(row.get("last_fetch_at")),
            stale=bool(row.get("stale")), render_hash=row.get("render_hash"),
            missing_syncs=int(row.get("missing_syncs") or 0), games=games,
        )
        rem = self.get_reminder(row["id"])
        if rem:
            match.reminder_due_at = parse_dt(rem.get("due_at"))
            match.reminder_status = rem.get("status") or "pending"
            if rem.get("sent_at"):
                match.reminder_sent_at = parse_dt(rem.get("sent_at"))
        return match

    def list_matches(self, *, statuses: tuple[str, ...] | None = None, limit: int = 50) -> list[MatchRecord]:
        return [self._row_to_match(r) for r in self.list_match_rows(statuses=statuses, limit=limit)]

    # ---- reminders --------------------------------------------------------
    def get_reminder(self, match_id: str) -> dict[str, Any] | None:
        return self._fetchone("SELECT * FROM reminders WHERE match_id=?", (str(match_id),))

    def ensure_reminder(self, match_id: str, scheduled_at: datetime, reminder_minutes: int) -> None:
        from datetime import timedelta
        due = scheduled_at - timedelta(minutes=reminder_minutes)
        now = iso(utc_now())
        existing = self.get_reminder(match_id)
        if existing is None:
            self._execute(
                "INSERT INTO reminders(match_id,due_at,scheduled_at,status,updated_at) VALUES(?,?,?,?,?)",
                (str(match_id), iso(due), iso(scheduled_at), "pending", now),
            )
            return
        old_scheduled = existing.get("scheduled_at")
        if old_scheduled != iso(scheduled_at):
            # Schedule changed: recompute the reminder. A new alert is allowed
            # for the new official start time.
            self._execute(
                "UPDATE reminders SET due_at=?, scheduled_at=?, sent_at=NULL, status='pending', message_id=NULL, attempts=0, last_error=NULL, updated_at=? WHERE match_id=?",
                (iso(due), iso(scheduled_at), now, str(match_id)),
            )

    def reset_reminder_pending(self, match_id: str, status: str = "pending") -> None:
        self._execute("UPDATE reminders SET status=?, updated_at=? WHERE match_id=?", (status, iso(utc_now()), str(match_id)))

    def due_reminders(self, now: datetime) -> list[dict[str, Any]]:
        return self._fetchall(
            "SELECT r.* FROM reminders r JOIN matches m ON m.id=r.match_id "
            "WHERE r.status='pending' AND r.due_at <= ? AND m.status='upcoming' "
            "ORDER BY r.due_at ASC",
            (iso(now),),
        )

    def mark_reminder(self, match_id: str, status: str, *, message_id: str | None = None, error: str | None = None) -> None:
        now = iso(utc_now())
        if status == "sent":
            self._execute(
                "UPDATE reminders SET status='sent', sent_at=?, message_id=?, attempts=attempts+1, last_error=NULL, updated_at=? WHERE match_id=?",
                (now, message_id, now, str(match_id)),
            )
            self.update_match(match_id, reminder_sent_at=utc_now())
        elif status == "failed":
            self._execute(
                "UPDATE reminders SET attempts=attempts+1, last_error=?, updated_at=? WHERE match_id=?",
                (error, now, str(match_id)),
            )
        else:
            self._execute(
                "UPDATE reminders SET status=?, updated_at=? WHERE match_id=?",
                (status, now, str(match_id)),
            )

    # ---- logging / health -------------------------------------------------
    def log_delivery(self, match_id: str | None, action: str, status: str, detail: str | None = None) -> None:
        self._execute(
            "INSERT INTO delivery_log(match_id,action,status,detail,created_at) VALUES(?,?,?,?,?)",
            (str(match_id) if match_id else None, action, status, detail, iso(utc_now())),
        )

    def start_ingest_run(self, run_type: str) -> int:
        cur = self._execute(
            "INSERT INTO ingest_runs(run_type,started_at,ok,detail) VALUES(?,?,0,?)",
            (run_type, iso(utc_now()), "running"),
        )
        return int(cur.lastrowid)

    def finish_ingest_run(self, run_id: int, ok: bool, detail: str | None = None) -> None:
        self._execute(
            "UPDATE ingest_runs SET finished_at=?, ok=?, detail=? WHERE id=?",
            (iso(utc_now()), int(ok), detail, int(run_id)),
        )

    def last_ingest_run(self, run_type: str) -> dict[str, Any] | None:
        return self._fetchone(
            "SELECT * FROM ingest_runs WHERE run_type=? ORDER BY id DESC LIMIT 1", (run_type,)
        )
