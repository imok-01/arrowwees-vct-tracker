from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"


def load_json(name: str) -> dict[str, Any]:
    with (CONFIG_DIR / name).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def load_dotenv(path: Path | None = None) -> None:
    """Load simple KEY=VALUE lines from .env without overriding real env vars."""
    path = path or (ROOT / ".env")
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _int_env(name: str, default: int | None = None) -> int | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    discord_token: str | None = None
    grid_api_key: str | None = None
    guild_id: int = 1582701893808029729
    channel_id: int | None = None
    alerts_role_id: int | None = None
    regional_alert_roles: dict[str, int] = field(default_factory=dict)
    db_path: Path = ROOT / "data" / "vct_tracker.sqlite3"
    discovery_days: int = 45
    discovery_back_days: int = 21
    discovery_interval_seconds: int = 900
    poll_interval_seconds: int = 60
    reminder_minutes: int = 15
    data_delay_minutes: int = 5
    stale_seconds: int = 600
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        guild = load_json("guild.json") if (CONFIG_DIR / "guild.json").exists() else {}
        guild_id = _int_env("DISCORD_GUILD_ID", int(guild.get("guild_id", 1582701893808029729))) or 1582701893808029729
        channel_id = _int_env("VCT_CHANNEL_ID", guild.get("channel_id"))
        alerts_role_id = _int_env("VCT_ALERTS_ROLE_ID", guild.get("alerts_role_id"))
        regional_raw = guild.get("regional_alert_role_ids") or {}
        regional = {
            "Americas": _int_env("VCT_AMERICAS_ALERTS_ROLE_ID", regional_raw.get("Americas")),
            "EMEA": _int_env("VCT_EMEA_ALERTS_ROLE_ID", regional_raw.get("EMEA")),
            "Pacific": _int_env("VCT_PACIFIC_ALERTS_ROLE_ID", regional_raw.get("Pacific")),
            "China": _int_env("VCT_CHINA_ALERTS_ROLE_ID", regional_raw.get("China")),
        }
        db_raw = os.getenv("VCT_DB_PATH", str(ROOT / "data" / "vct_tracker.sqlite3")).strip()
        db_path = Path(db_raw)
        if not db_path.is_absolute():
            db_path = ROOT / db_path
        return cls(
            discord_token=os.getenv("DISCORD_TOKEN", "").strip() or None,
            grid_api_key=os.getenv("GRID_API_KEY", "").strip() or None,
            guild_id=guild_id,
            channel_id=channel_id,
            alerts_role_id=alerts_role_id,
            regional_alert_roles={k: v for k, v in regional.items() if v},
            db_path=db_path,
            discovery_days=_int_env("VCT_DISCOVERY_DAYS", 45) or 45,
            discovery_back_days=_int_env("VCT_DISCOVERY_BACK_DAYS", 21) or 21,
            discovery_interval_seconds=_int_env("VCT_DISCOVERY_INTERVAL_SECONDS", 900) or 900,
            poll_interval_seconds=_int_env("VCT_POLL_INTERVAL_SECONDS", 60) or 60,
            reminder_minutes=_int_env("VCT_REMINDER_MINUTES", 15) or 15,
            data_delay_minutes=_int_env("VCT_DATA_DELAY_MINUTES", 5) or 5,
            stale_seconds=_int_env("VCT_STALE_SECONDS", 600) or 600,
            log_level=os.getenv("VCT_LOG_LEVEL", "INFO").strip().upper() or "INFO",
        )

    def validate_secrets(self) -> list[str]:
        missing: list[str] = []
        if not self.discord_token:
            missing.append("DISCORD_TOKEN")
        if not self.grid_api_key:
            missing.append("GRID_API_KEY")
        return missing
