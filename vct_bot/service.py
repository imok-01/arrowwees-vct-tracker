from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol
from urllib.parse import urlparse

from .competitions import CompetitionFilter, clean_event_name
from .config import Settings, load_json
from .database import Database
from .grid_client import GridError
from .models import MatchRecord, SeriesState, iso, parse_dt, utc_now
from .render import RenderedCard, render_match_card, render_reminder

logger = logging.getLogger(__name__)


class Notifier(Protocol):
    async def upsert_card(self, match: MatchRecord, card: RenderedCard) -> tuple[int | None, int | None]:
        ...

    async def send_reminder(self, match: MatchRecord, card: RenderedCard) -> int | None:
        ...


@dataclass
class SyncReport:
    ok: bool
    approved: int = 0
    new: int = 0
    updated: int = 0
    cancelled: int = 0
    backfilled: int = 0
    backfill_errors: int = 0
    warnings: list[str] | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok, "approved": self.approved, "new": self.new,
            "updated": self.updated, "cancelled": self.cancelled, "backfilled": self.backfilled, "backfill_errors": self.backfill_errors,
            "warnings": self.warnings or [], "error": self.error,
        }


class VCTService:
    def __init__(
        self,
        db: Database,
        grid: Any,
        competition_filter: CompetitionFilter,
        settings: Settings,
        *,
        notifier: Notifier | None = None,
        streams: dict[str, Any] | None = None,
    ):
        self.db = db
        self.grid = grid
        self.filter = competition_filter
        self.settings = settings
        self.notifier = notifier
        self.streams = streams or load_json("streams.json")

    # ---- helpers ----------------------------------------------------------
    def _allow_block(self) -> tuple[list[str], list[str]]:
        allow = self.db.get_setting("event_allowlist", [])
        block = self.db.get_setting("event_blocklist", [])
        return list(allow or []), list(block or [])

    def _classify(self, match: MatchRecord):
        allow, block = self._allow_block()
        return self.filter.classify(
            match.tournament_name,
            match.title_name,
            extra_allow=allow,
            extra_block=block,
        )

    async def _publish_or_edit(self, match: MatchRecord, card: RenderedCard) -> None:
        if self.notifier is None:
            return
        try:
            if match.channel_id and match.message_id:
                if match.render_hash == card.hash:
                    return
                channel_id, message_id = await self.notifier.upsert_card(match, card)
                if channel_id and message_id:
                    self.db.update_match(match.id, channel_id=channel_id, message_id=message_id, render_hash=card.hash)
                    match.channel_id = channel_id
                    match.message_id = message_id
                else:
                    self.db.update_match(match.id, render_hash=card.hash)
                self.db.log_delivery(match.id, "edit_card", "ok")
            else:
                channel_id, message_id = await self.notifier.upsert_card(match, card)
                if channel_id and message_id:
                    self.db.update_match(match.id, channel_id=channel_id, message_id=message_id, render_hash=card.hash)
                    match.channel_id = channel_id
                    match.message_id = message_id
                    self.db.log_delivery(match.id, "publish_card", "ok")
        except Exception as exc:  # never crash the loop; log and retry later
            logger.exception("Discord card delivery failed for %s: %s", match.id, exc)
            self.db.log_delivery(match.id, "card_delivery", "error", str(exc)[:300])

    # ---- discovery --------------------------------------------------------
    async def sync_schedule(self, now: datetime | None = None) -> SyncReport:
        now = now or utc_now()
        if self.grid is None:
            report = SyncReport(ok=False, error="GRID_API_KEY is not configured")
            self.db.log_delivery(None, "sync_schedule", "error", report.error)
            return report
        run_id = self.db.start_ingest_run("discovery")
        try:
            title_id = await self.grid.find_valorant_title_id()
            start = now - timedelta(days=self.settings.discovery_back_days)
            end = now + timedelta(days=self.settings.discovery_days)
            central, warnings = await self.grid.discover_series(
                start=start, end=end, title_id=title_id, days=self.settings.discovery_days
            )
            approved: list[MatchRecord] = []
            for candidate in central:
                cls = self._classify(candidate)
                if not cls.approved:
                    continue
                candidate.region = cls.region
                candidate.taxonomy = cls.taxonomy
                candidate.event_name = clean_event_name(candidate.tournament_name, candidate.event_name)
                approved.append(candidate)

            report = SyncReport(ok=True, approved=len(approved), warnings=list(warnings))
            approved_ids = {m.id for m in approved}
            newly_past_ids: list[str] = []
            for match in approved:
                existing = self.db.get_match_row(match.id)
                if existing is None:
                    self.db.insert_match(match, region=match.region, taxonomy=match.taxonomy)
                    if match.scheduled_at > now:
                        self.db.ensure_reminder(match.id, match.scheduled_at, self.settings.reminder_minutes)
                    else:
                        newly_past_ids.append(match.id)
                    self.db.log_delivery(match.id, "discovered", "ok", match.event_name)
                    report.new += 1
                    continue
                old_scheduled = parse_dt(existing.get("scheduled_at"))
                schedule_changed = old_scheduled != match.scheduled_at
                old_status = existing.get("status") or "upcoming"
                new_status = old_status
                if old_status not in ("finished", "cancelled") and schedule_changed:
                    new_status = "upcoming" if match.scheduled_at > now else old_status
                fields: dict[str, Any] = {
                    "event_id": match.event_id,
                    "tournament_name": match.tournament_name,
                    "event_name": match.event_name,
                    "title_name": match.title_name,
                    "region": match.region,
                    "taxonomy": match.taxonomy,
                    "scheduled_at": match.scheduled_at,
                    "format_name": match.format_name,
                    "format_short": match.format_short,
                    "team1_id": match.team1.id, "team1_name": match.team1.name,
                    "team1_short": match.team1.short, "team1_logo": match.team1.logo_url,
                    "team2_id": match.team2.id, "team2_name": match.team2.name,
                    "team2_short": match.team2.short, "team2_logo": match.team2.logo_url,
                    "status": new_status,
                    "missing_syncs": 0,
                    "data_updated_at": match.data_updated_at,
                }
                if match.stream_url:
                    fields["stream_url"] = match.stream_url
                elif not existing.get("stream_url"):
                    fallback, _ = self._fallback_stream(match, new_status)
                    if fallback:
                        fields["stream_url"] = fallback
                self.db.update_match(match.id, **fields)
                if new_status in ("upcoming", "postponed"):
                    self.db.ensure_reminder(match.id, match.scheduled_at, self.settings.reminder_minutes)
                if schedule_changed:
                    self.db.log_delivery(match.id, "rescheduled", "ok", f"{iso(old_scheduled)} -> {iso(match.scheduled_at)}")
                report.updated += 1

            # Cancellation detection: only after two complete discovery passes
            # where the series is absent from the official window. This avoids
            # cancelling on a partial page or temporary API gap.
            if not warnings:
                window_start = now - timedelta(hours=2)
                window_end = end
                rows = self.db.list_match_rows(statuses=("upcoming", "postponed"), limit=200)
                for row in rows:
                    if row["id"] in approved_ids:
                        continue
                    scheduled = parse_dt(row.get("scheduled_at"))
                    if not scheduled or scheduled < window_start or scheduled > window_end:
                        continue
                    missing = int(row.get("missing_syncs") or 0) + 1
                    if missing >= 2:
                        self.db.update_match(row["id"], status="cancelled", missing_syncs=missing)
                        self.db.reset_reminder_pending(row["id"], "cancelled")
                        self.db.log_delivery(row["id"], "cancelled", "ok", "Absent from two complete official schedule syncs")
                        report.cancelled += 1
                    else:
                        self.db.update_match(row["id"], missing_syncs=missing)

            # Silent backfill: resolve past-due approved matches (newly found or
            # previously inserted without a successful Series State fetch) so
            # results/history are correct without flooding the channel.
            backfill_ids: list[str] = []
            _seen: set[str] = set()
            for _mid in newly_past_ids:
                if _mid not in _seen:
                    _seen.add(_mid)
                    backfill_ids.append(_mid)
            for _row in self.db.list_match_rows(statuses=("upcoming", "postponed"), limit=200):
                if len(backfill_ids) >= 10:
                    break
                if _row["id"] in _seen:
                    continue
                _sched = parse_dt(_row.get("scheduled_at"))
                if _sched and _sched < now - timedelta(hours=2) and not _row.get("last_success_at"):
                    _seen.add(_row["id"])
                    backfill_ids.append(_row["id"])
            for _mid in backfill_ids[:10]:
                _res = await self.poll_match(_mid, now, publish=False)
                if _res.get("ok"):
                    report.backfilled += 1
                else:
                    report.backfill_errors += 1
            self.db.finish_ingest_run(run_id, True, f"approved={report.approved} new={report.new} updated={report.updated} cancelled={report.cancelled} backfilled={report.backfilled} backfill_errors={report.backfill_errors}")
            return report
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            logger.exception("Discovery failed")
            self.db.finish_ingest_run(run_id, False, message[:500])
            self.db.log_delivery(None, "sync_schedule", "error", message[:300])
            return SyncReport(ok=False, error=message, warnings=[])

    def _fallback_stream(self, match: MatchRecord, status: str) -> tuple[str | None, str]:
        from .render import official_stream
        return official_stream(match, self.streams, phase="live" if status == "live" else ("finished" if status == "finished" else "upcoming"))

    # ---- live state -------------------------------------------------------
    async def poll_match(self, match_id: str, now: datetime | None = None, *, publish: bool = True) -> dict[str, Any]:
        now = now or utc_now()
        row = self.db.get_match_row(match_id)
        if row is None:
            return {"ok": False, "error": "match not found"}
        if self.grid is None:
            return {"ok": False, "error": "GRID_API_KEY is not configured"}
        existing = self.db.load_match(match_id)
        if existing is None:
            return {"ok": False, "error": "match not found"}
        self.db.update_match(match_id, last_fetch_at=now)
        try:
            state: SeriesState = await self.grid.get_series_state(match_id)
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            logger.warning("Series State failed for %s: %s", match_id, message)
            last_success = existing.last_success_at
            is_stale = bool(existing.status == "live" and (not last_success or (now - last_success).total_seconds() > self.settings.stale_seconds))
            self.db.update_match(match_id, stale=int(is_stale), last_fetch_at=now)
            self.db.log_delivery(match_id, "poll_state", "error", message[:300])
            fresh = self.db.load_match(match_id)
            if fresh and is_stale:
                card = render_match_card(fresh, None, self.settings, self.streams, now=now)
                if publish:
                    await self._publish_or_edit(fresh, card)
            return {"ok": False, "error": message, "stale": is_stale}

        # Resolve status conservatively. Never downgrade a final result from a
        # temporary empty state; show stale instead.
        if state.finished:
            new_status = "finished"
        elif state.started:
            new_status = "live"
        elif existing.status == "finished":
            new_status = "finished"
        elif existing.status == "cancelled":
            new_status = "cancelled"
        elif now > existing.scheduled_at + timedelta(hours=2):
            new_status = "postponed"
        else:
            new_status = "upcoming"

        data_time = state.updated_at or now
        stale = False
        if new_status == "live":
            age = (now - data_time).total_seconds()
            stale = (not state.valid) or age > self.settings.stale_seconds
        elif not state.valid:
            stale = True

        self.db.save_series_state(state)
        updates: dict[str, Any] = {
            "status": new_status,
            "last_success_at": now,
            "last_fetch_at": now,
            "data_updated_at": data_time,
            "stale": int(stale),
        }
        if new_status == "live" and existing.status != "live":
            updates["live_started_at"] = state.started_at or now
        if new_status == "finished" and existing.status != "finished":
            updates["finished_at"] = state.updated_at or now
        # Team names can be refreshed from Series State (more current than static data)
        if state.team1 and state.team1.name and state.team1.name != "TBD":
            updates["team1_name"] = state.team1.name
        if state.team2 and state.team2.name and state.team2.name != "TBD":
            updates["team2_name"] = state.team2.name
        if new_status in ("live", "finished", "postponed", "cancelled"):
            rem = self.db.get_reminder(match_id)
            if rem and rem.get("status") == "pending":
                self.db.mark_reminder(match_id, "skipped_live" if new_status in ("live", "finished") else f"skipped_{new_status}")
        self.db.update_match(match_id, **updates)
        fresh = self.db.load_match(match_id)
        if fresh:
            card = render_match_card(fresh, state, self.settings, self.streams, now=now)
            if publish:
                await self._publish_or_edit(fresh, card)
        self.db.log_delivery(match_id, "poll_state", "ok", f"status={new_status} stale={stale}")
        return {"ok": True, "status": new_status, "stale": stale}

    async def poll_active(self, now: datetime | None = None) -> dict[str, int]:
        now = now or utc_now()
        rows = self.db.list_match_rows(statuses=("upcoming", "live"), limit=200)
        polled = 0
        errors = 0
        for row in rows:
            scheduled = parse_dt(row.get("scheduled_at"))
            if not scheduled:
                continue
            status = row.get("status")
            if status == "live" or (now + timedelta(seconds=90) >= scheduled >= now - timedelta(hours=6)):
                polled += 1
                result = await self.poll_match(row["id"], now)
                if not result.get("ok"):
                    errors += 1
            elif status == "upcoming" and now > scheduled + timedelta(hours=2):
                self.db.update_match(row["id"], status="postponed")
                self.db.reset_reminder_pending(row["id"], "skipped_live")
                card_match = self.db.load_match(row["id"])
                if card_match:
                    card = render_match_card(card_match, None, self.settings, self.streams, now=now)
                    await self._publish_or_edit(card_match, card)
        return {"polled": polled, "errors": errors}

    # ---- reminders --------------------------------------------------------
    async def send_due_reminders(self, now: datetime | None = None) -> dict[str, int]:
        now = now or utc_now()
        reminders = self.db.due_reminders(now)
        sent = skipped = failed = 0
        role_id = self.settings.alerts_role_id or self.db.get_setting("alerts_role_id")
        for rem in reminders:
            match = self.db.load_match(rem["match_id"])
            if not match:
                continue
            if match.status != "upcoming" or match.scheduled_at <= now:
                self.db.mark_reminder(match.id, "skipped_live" if match.scheduled_at <= now else "skipped_cancelled")
                skipped += 1
                continue
            if self.notifier is None:
                failed += 1
                continue
            card = render_reminder(match, self.settings, role_id=int(role_id) if role_id else None, streams=self.streams, now=now)
            try:
                message_id = await self.notifier.send_reminder(match, card)
                if not message_id:
                    raise RuntimeError("notifier returned no message id")
                self.db.mark_reminder(match.id, "sent", message_id=str(message_id))
                self.db.log_delivery(match.id, "reminder", "ok", f"scheduled={iso(match.scheduled_at)}")
                sent += 1
            except Exception as exc:
                self.db.mark_reminder(match.id, "failed", error=str(exc)[:300])
                self.db.log_delivery(match.id, "reminder", "error", str(exc)[:300])
                failed += 1
        return {"due": len(reminders), "sent": sent, "skipped": skipped, "failed": failed}

    # ---- admin operations -------------------------------------------------
    def allow_event(self, tournament_name: str) -> None:
        allow, _ = self._allow_block()
        if tournament_name not in allow:
            allow.append(tournament_name)
            self.db.set_setting("event_allowlist", allow)

    def block_event(self, tournament_name: str) -> None:
        _, block = self._allow_block()
        if tournament_name not in block:
            block.append(tournament_name)
            self.db.set_setting("event_blocklist", block)

    def set_vlr_url(self, match_id: str, url: str) -> tuple[bool, str]:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or host not in {"www.vlr.gg", "vlr.gg"}:
            return False, "VLR link must be an https://www.vlr.gg match page URL."
        path_parts = [p for p in parsed.path.split("/") if p]
        if not path_parts or not path_parts[0].isdigit():
            return False, "VLR link must contain the numeric match-page ID (for example https://www.vlr.gg/123456/...)."
        if not self.db.get_match_row(match_id):
            return False, "Match ID not found."
        self.db.update_match(match_id, vlr_url=url, vlr_verified=1)
        self.db.log_delivery(match_id, "vlr_link", "ok", "Admin verified exact match page")
        return True, "VLR match page saved as verified."

    def cancel_match(self, match_id: str, reason: str = "Cancelled by admin") -> bool:
        if not self.db.get_match_row(match_id):
            return False
        self.db.update_match(match_id, status="cancelled")
        self.db.reset_reminder_pending(match_id, "cancelled")
        self.db.log_delivery(match_id, "cancelled", "ok", reason[:300])
        return True

    # ---- status / data access ---------------------------------------------
    async def get_status(self) -> dict[str, Any]:
        now = utc_now()
        counts = {}
        for status in ("upcoming", "live", "finished", "postponed", "cancelled"):
            counts[status] = len(self.db.list_match_rows(statuses=(status,), limit=1000))
        grid_status = getattr(self.grid, "status", None)
        last_discovery = self.db.last_ingest_run("discovery")
        live_rows = self.db.list_match_rows(statuses=("live",), limit=100)
        stale_live = sum(1 for r in live_rows if r.get("stale"))
        return {
            "now": iso(now),
            "grid_configured": self.grid is not None,
            "grid_connected": bool(grid_status and grid_status.last_central_success),
            "last_central_success": getattr(grid_status, "last_central_success", None) if grid_status else None,
            "last_series_success": getattr(grid_status, "last_series_success", None) if grid_status else None,
            "last_error": getattr(grid_status, "last_error", None) if grid_status else None,
            "data_delay_minutes": self.settings.data_delay_minutes,
            "active": counts,
            "stale_live": stale_live,
            "last_discovery": last_discovery,
        }
