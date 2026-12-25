from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import aiohttp

from .models import MatchRecord, SeriesState, iso, match_from_central_node, state_from_grid, utc_now
from .queries import DISCOVER_SERIES_QUERY, SERIES_STATE_QUERY, TITLES_QUERY

logger = logging.getLogger(__name__)

CENTRAL_URL = "https://api-op.grid.gg/central-data/graphql"
SERIES_URL = "https://api-op.grid.gg/live-data-feed/series-state/graphql"


class GridError(RuntimeError):
    pass


class GridAuthError(GridError):
    pass


@dataclass
class GridStatus:
    last_central_success: str | None = None
    last_series_success: str | None = None
    last_error: str | None = None
    central_requests: int = 0
    series_requests: int = 0
    last_http_status: int | None = None


class SpacingLimiter:
    """Simple spacing limiter. GRID OA allows 20 Central req/min and
    180 Series State req/min overall, 6 req/min per series."""

    def __init__(self) -> None:
        self._last: dict[str, float] = {}

    async def wait(self, bucket: str, min_interval: float) -> None:
        now = time.monotonic()
        last = self._last.get(bucket)
        if last is not None:
            wait_for = last + min_interval - now
            if wait_for > 0:
                await asyncio.sleep(wait_for)
        self._last[bucket] = time.monotonic()


class GridClient:
    def __init__(
        self,
        api_key: str,
        *,
        session: aiohttp.ClientSession | None = None,
        central_url: str = CENTRAL_URL,
        series_url: str = SERIES_URL,
        timeout_seconds: int = 25,
    ):
        if not api_key:
            raise ValueError("GRID_API_KEY is required")
        self._api_key = api_key
        self._session = session
        self._owns_session = session is None
        self.central_url = central_url
        self.series_url = series_url
        self.timeout = aiohttp.ClientTimeout(total=timeout_seconds)
        self.limiter = SpacingLimiter()
        self.status = GridStatus()
        self._title_cache: tuple[str, float] | None = None

    async def __aenter__(self) -> "GridClient":
        await self._ensure_session()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=self.timeout)
            self._owns_session = True
        return self._session

    async def close(self) -> None:
        if self._session and self._owns_session and not self._session.closed:
            await self._session.close()

    async def _post(
        self,
        url: str,
        query: str,
        variables: dict[str, Any],
        *,
        bucket: str,
        min_interval: float,
    ) -> dict[str, Any]:
        session = await self._ensure_session()
        headers = {"x-api-key": self._api_key, "content-type": "application/json"}
        attempts = 4
        last_error: Exception | None = None
        for attempt in range(attempts):
            await self.limiter.wait(bucket, min_interval)
            try:
                async with session.post(url, json={"query": query, "variables": variables}, headers=headers, timeout=self.timeout) as resp:
                    self.status.last_http_status = resp.status
                    if resp.status in (401, 403):
                        self.status.last_error = f"GRID authentication failed (HTTP {resp.status})"
                        raise GridAuthError(self.status.last_error)
                    if resp.status == 429:
                        retry_after = resp.headers.get("Retry-After")
                        delay = 20.0
                        if retry_after:
                            try:
                                delay = max(float(retry_after), 2.0)
                            except ValueError:
                                pass
                        self.status.last_error = "GRID rate limit (HTTP 429); backing off"
                        logger.warning("GRID 429; sleeping %.1fs", delay)
                        await asyncio.sleep(min(delay, 60.0))
                        continue
                    if resp.status >= 500:
                        text = await resp.text()
                        last_error = GridError(f"GRID server error HTTP {resp.status}")
                        self.status.last_error = str(last_error)
                        logger.warning("GRID HTTP %s; retry %s", resp.status, attempt + 1)
                        await asyncio.sleep(min(2 ** attempt, 15))
                        continue
                    if resp.status >= 400:
                        text = await resp.text()
                        message = text[:400]
                        self.status.last_error = f"GRID HTTP {resp.status}: {message}"
                        raise GridError(self.status.last_error)
                    payload = await resp.json()
                    if payload.get("errors"):
                        errors = payload["errors"]
                        message = "; ".join(str(e.get("message", "GraphQL error")) for e in errors[:3])
                        self.status.last_error = f"GRID GraphQL error: {message}"
                        raise GridError(self.status.last_error)
            except GridAuthError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                last_error = GridError(f"GRID connection error: {type(exc).__name__}")
                self.status.last_error = str(last_error)
                logger.warning("GRID connection error (%s); retry %s", type(exc).__name__, attempt + 1)
                await asyncio.sleep(min(2 ** attempt, 15))
                continue
            if bucket == "central":
                self.status.central_requests += 1
                self.status.last_central_success = iso(utc_now())
            else:
                self.status.series_requests += 1
                self.status.last_series_success = iso(utc_now())
            self.status.last_error = None
            return payload
        raise last_error or GridError("GRID request failed after retries")

    async def get_titles(self) -> list[dict[str, Any]]:
        payload = await self._post(CENTRAL_URL, TITLES_QUERY, {}, bucket="central", min_interval=3.1)
        return list((payload.get("data") or {}).get("titles") or [])

    async def find_valorant_title_id(self) -> str:
        if self._title_cache and time.monotonic() - self._title_cache[1] < 86400:
            return self._title_cache[0]
        titles = await self.get_titles()
        for title in titles:
            combined = f"{title.get('name', '')} {title.get('nameShortened', '')}".lower()
            if "valorant" in combined:
                title_id = str(title["id"])
                self._title_cache = (title_id, time.monotonic())
                return title_id
        raise GridError("VALORANT title was not found in GRID titles response")

    async def discover_series(
        self,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        title_id: str | None = None,
        days: int = 10,
        max_pages: int = 20,
    ) -> tuple[list[MatchRecord], list[str]]:
        """Return approved-series candidates and non-fatal page warnings.

        Filtering to official VCT competitions happens in the service so the
        allowlist stays editable without changing the query.
        """
        now = utc_now()
        start = start or now - timedelta(days=21)
        end = end or now + timedelta(days=days)
        title_id = title_id or await self.find_valorant_title_id()
        matches: list[MatchRecord] = []
        warnings: list[str] = []
        after: str | None = None
        for _ in range(max_pages):
            payload = await self._post(
                CENTRAL_URL,
                DISCOVER_SERIES_QUERY,
                {
                    "startGte": iso(start),
                    "startLte": iso(end),
                    "titleId": title_id,
                    "after": after,
                },
                bucket="central",
                min_interval=3.1,
            )
            data = (payload.get("data") or {}).get("allSeries") or {}
            for edge in data.get("edges") or []:
                node = edge.get("node") or {}
                try:
                    matches.append(match_from_central_node(node))
                except Exception as exc:
                    warnings.append(f"series {node.get('id')}: {exc}")
            page_info = data.get("pageInfo") or {}
            if not page_info.get("hasNextPage"):
                break
            after = page_info.get("endCursor")
            if not after:
                break
        else:
            warnings.append("Central Data pagination stopped at max_pages")
        return matches, warnings

    async def get_series_state(self, series_id: str) -> SeriesState:
        payload = await self._post(
            SERIES_URL,
            SERIES_STATE_QUERY,
            {"id": str(series_id)},
            bucket=f"series:{series_id}",
            min_interval=10.1,
        )
        await self.limiter.wait("series-all", 0.35)
        return state_from_grid(payload, str(series_id))
