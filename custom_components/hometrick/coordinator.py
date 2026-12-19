"""DataUpdateCoordinator for HomeTrick with dynamic live polling and bus events.

Polling and event lifecycle:
    IDLE / SCHEDULED (> pre-match window) --[15m]--> fetch_status()
            |
            v  (hours_until <= PRE_MATCH_WINDOW_HOURS or state == LIVE)
    PRE-MATCH / LIVE --[60s]--> fetch_status() -> fire unseen hometrick_match_event
            |
            v  (LIVE -> FINISHED transition, once)
    auto-export Markdown dossiers -> revert to 15m idle polling
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant  # type: ignore
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed  # type: ignore

from .client import HattrickClient
from .const import (
    DEFAULT_EXPORT_SUBDIR,
    DOMAIN,
    EVENT_MATCH_EVENT,
    POLL_INTERVAL_IDLE,
    POLL_INTERVAL_LIVE,
    PRE_MATCH_WINDOW_HOURS,
)

_LOGGER = logging.getLogger(__name__)


class HattrickDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinates CHPP polling, live match events, and post-match Markdown exports.

    Responsibilities:
    - Poll `HattrickClient.fetch_status` inside Home Assistant's executor.
    - Switch polling cadence between 15m idle and 60s live/pre-match.
    - Track the event watermark and emit unseen `hometrick_match_event` bus events.
    - Trigger a one-shot post-match Markdown export on `LIVE -> FINISHED`.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        client: HattrickClient,
        export_dir: str | Path | None = None,
    ) -> None:
        """Initialise the coordinator with idle polling and event watermark state."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=POLL_INTERVAL_IDLE,
        )
        self.client = client
        self.export_dir = (
            Path(export_dir)
            if export_dir is not None
            else Path(hass.config.path(*DEFAULT_EXPORT_SUBDIR))
        )
        self._previous_state: str | None = None
        self._last_live_match_id: int = 0
        self._last_event_id: int = 0

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch CHPP status, adjust polling cadence, emit live events, and run post-match export."""
        # 1. Fetch latest CHPP snapshot in executor.
        try:
            data = await self.hass.async_add_executor_job(self.client.fetch_status)
        except Exception as error:
            raise UpdateFailed(f"Error fetching Hattrick status: {error}") from error

        state = str(data.get("state", "IDLE"))
        next_match = data.get("next_match") or {}
        live = data.get("live") or {}

        # 2. Adapt polling cadence and emit unseen live match events.
        self._update_polling_interval(state, next_match)
        self._dispatch_live_events(state, live)

        # Auto-export Markdown dossiers once when a live match transitions to finished.
        if self._previous_state == "LIVE" and state == "FINISHED":
            await self._safe_export_markdown()

        self._previous_state = state
        return data

    def _update_polling_interval(self, state: str, next_match: dict[str, Any]) -> None:
        """Switch between 15m idle polling and 60s live/pre-match polling."""
        hours_until = next_match.get("hours_until")
        imminent = (
            state == "SCHEDULED"
            and hours_until is not None
            and float(hours_until) <= PRE_MATCH_WINDOW_HOURS
        )
        target = POLL_INTERVAL_LIVE if (state == "LIVE" or imminent) else POLL_INTERVAL_IDLE
        if self.update_interval != target:
            _LOGGER.debug("Switching Hattrick update interval to %s (state=%s)", target, state)
            self.update_interval = target

    def _build_event_payloads(
        self, live: dict[str, Any], match_id: int, last_event_id: int
    ) -> list[dict[str, Any]]:
        """Build bus event payloads for unseen live events, or a summary fallback."""
        home_goals = int(live.get("home_goals", 0) or 0)
        away_goals = int(live.get("away_goals", 0) or 0)
        default_minute = int(live.get("minute", 0) or 0)
        new_events = [
            event
            for event in (live.get("events") or ())
            if int(event.get("id", 0) or 0) > self._last_event_id
        ]
        if not new_events:
            # Fall back to summary fields if events list omits items newer than the watermark.
            return [
                {
                    "event_id": last_event_id,
                    "match_id": match_id,
                    "type": str(live.get("last_event_type", "INFO")),
                    "text": str(live.get("last_event_text", "")),
                    "home_goals": home_goals,
                    "away_goals": away_goals,
                    "minute": default_minute,
                }
            ]
        return [
            {
                "event_id": int(event.get("id", 0) or 0),
                "match_id": match_id,
                "type": str(event.get("type", "INFO")),
                "text": str(event.get("text", "")),
                "home_goals": home_goals,
                "away_goals": away_goals,
                "minute": int(event.get("minute", default_minute) or 0),
            }
            for event in new_events
        ]

    def _dispatch_live_events(self, state: str, live: dict[str, Any]) -> None:
        """Fire `hometrick_match_event` bus events for unseen live match events."""
        match_id = int(live.get("match_id", 0) or 0)
        # Reset event watermark whenever a different match starts.
        if match_id and match_id != self._last_live_match_id:
            self._last_live_match_id = match_id
            self._last_event_id = 0

        if state != "LIVE" and not live.get("is_live"):
            return

        last_event_id = int(live.get("last_event_id", 0) or 0)
        # Deduplicate events already fired in previous 60s polls.
        if last_event_id <= self._last_event_id:
            return

        for payload in self._build_event_payloads(live, match_id, last_event_id):
            self.hass.bus.async_fire(EVENT_MATCH_EVENT, payload)

        self._last_event_id = last_event_id

    async def async_export_markdown(
        self, output_dir: str | Path | None = None, language: str | None = None
    ) -> dict[str, Path]:
        """Export squad and scouting Markdown dossiers in the executor."""
        target_dir = Path(output_dir) if output_dir is not None else self.export_dir
        if language is not None:
            return await self.hass.async_add_executor_job(
                lambda: self.client.export_markdown(target_dir, language=language)
            )
        return await self.hass.async_add_executor_job(
            self.client.export_markdown, target_dir
        )

    async def _safe_export_markdown(self) -> None:
        """Run automatic post-match Markdown export without failing the poll cycle."""
        try:
            paths = await self.async_export_markdown()
            _LOGGER.info("Post-match Hattrick Markdown export written: %s", paths)
        except Exception as error:
            _LOGGER.warning("Post-match Hattrick Markdown export failed: %s", error)
