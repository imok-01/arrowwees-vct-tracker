from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from .competitions import CompetitionFilter
from .config import Settings
from .database import Database
from .grid_client import GridClient
from .service import VCTService


def configure_logging(level: str) -> None:
    class JsonFormatter(logging.Formatter):
        def format(self, record: logging.LogRecord) -> str:
            payload = {
                "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
                "level": record.levelname,
                "logger": record.name,
                "message": record.getMessage(),
            }
            if record.exc_info:
                payload["exception"] = self.formatException(record.exc_info)
            return json.dumps(payload, ensure_ascii=False)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level, logging.INFO))


async def run_bot(settings: Settings) -> None:
    # Import discord only when running the live bot, so core tests do not need it.
    from .bot import VCTBot

    missing = settings.validate_secrets()
    if missing:
        raise SystemExit("Missing required environment variables: " + ", ".join(missing))
    db = Database(settings.db_path)
    grid = GridClient(settings.grid_api_key or "")
    bot = VCTBot(settings, db, VCTService(db, grid, CompetitionFilter(), settings))
    try:
        await bot.start(settings.discord_token or "")
    finally:
        await grid.close()
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="ArrowWee's VCT Tracker")
    parser.add_argument("--check-config", action="store_true", help="Validate config and print status without connecting")
    parser.add_argument("--init-db", action="store_true", help="Create the SQLite database and exit")
    args = parser.parse_args()
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    if args.check_config:
        db = Database(settings.db_path)
        try:
            data = {
                "guild_id": settings.guild_id,
                "channel_id": settings.channel_id,
                "alerts_role_id": settings.alerts_role_id,
                "regional_alert_roles": settings.regional_alert_roles,
                "missing_required_secrets": settings.validate_secrets(),
                "grid_configured": bool(settings.grid_api_key),
                "discord_token_configured": bool(settings.discord_token),
                "db_path": str(settings.db_path),
                "competition_filter_loaded": CompetitionFilter().data.get("version"),
            }
            print(json.dumps(data, indent=2))
        finally:
            db.close()
        return
    if args.init_db:
        db = Database(settings.db_path)
        db.close()
        print(f"Database ready: {settings.db_path}")
        return
    asyncio.run(run_bot(settings))


if __name__ == "__main__":
    main()
