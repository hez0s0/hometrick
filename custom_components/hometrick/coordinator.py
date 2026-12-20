"""DataUpdateCoordinator for HomeTrick with dynamic live polling and bus events.

Polling and event lifecycle:
    IDLE / SCHEDULED (> pre-match window) --[6h idle, 1h if lineup unset <=6h, or wakeup at kickoff-5m]--> fetch_status()
            |
            v  (hours_until <= PRE_MATCH_WINDOW_HOURS or state == LIVE)
    PRE-MATCH / LIVE --[60s..5m via next_event_minute]--> fetch_status() -> fire unseen hometrick_match_event
            |
            v  (LIVE -> FINISHED transition, once)
    optional auto-export Markdown dossiers (opt-in) -> revert to 6h idle polling
"""

from __future__ import annotations

from datetime import timedelta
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
    EVENT_TYPE_INFO,
    POLL_INTERVAL_IDLE,
    POLL_INTERVAL_LINEUP_CHECK,
    POLL_INTERVAL_LIVE,
    POLL_INTERVAL_LIVE_MAX,
    PRE_MATCH_WINDOW_HOURS,
    STATE_FINISHED,
    STATE_IDLE,
    STATE_LIVE,
    STATE_SCHEDULED,
)
from .formatting import (
    SCOUTING_REPORT_FILENAME,
    SERIES_REPORT_FILENAME,
    SQUAD_REPORT_FILENAME,
)

_LOGGER = logging.getLogger(__name__)

_REPORT_FILES: tuple[tuple[str, str], ...] = (
    ("squad", SQUAD_REPORT_FILENAME),
    ("scouting", SCOUTING_REPORT_FILENAME),
    ("series", SERIES_REPORT_FILENAME),
)


def _parse_report_markdown(raw_text: str) -> tuple[str | None, str]:
    """Strip YAML frontmatter for Lovelace rendering and extract `generated_at`."""
    lines = raw_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, raw_text.strip()

    generated_at: str | None = None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            body = "\n".join(lines[index + 1 :]).lstrip("\r\n")
            return generated_at, body
        if line.startswith("generated_at:"):
            generated_at = line.split(":", 1)[1].strip().strip('"').strip("'") or None
    return None, raw_text.strip()


def _read_reports_from_dir(
    target_dir: Path,
    exported_paths: dict[str, Path] | None = None,
) -> tuple[str | None, dict[str, str | None]]:
    """Read exported Markdown dossiers from disk with frontmatter stripped."""
    reports: dict[str, str | None] = {f"{key}_md": None for key, _ in _REPORT_FILES}
    latest_generated_at: str | None = None
    for key, filename in _REPORT_FILES:
        file_path = (exported_paths or {}).get(key) or (target_dir / filename)
        if not isinstance(file_path, Path) or not file_path.is_file():
            continue
        try:
            raw_text = file_path.read_text(encoding="utf-8")
        except OSError:
            continue
        generated_at, body = _parse_report_markdown(raw_text)
        reports[f"{key}_md"] = body
        if generated_at and (latest_generated_at is None or generated_at > latest_generated_at):
            latest_generated_at = generated_at
    return latest_generated_at, reports


class HattrickDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinates CHPP polling, live match events, and post-match Markdown exports.

    Responsibilities:
    - Poll `HattrickClient.fetch_status` inside Home Assistant's executor.
    - Switch polling cadence between 6h idle (with smart kickoff wakeup / 1h unset-lineup check) and 60s live/pre-match.
    - Track the event watermark and emit unseen `hometrick_match_event` bus events.
    - Trigger a one-shot post-match Markdown export on `LIVE -> FINISHED`.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        client: HattrickClient,
        export_dir: str | Path | None = None,
        auto_export: bool = False,
    ) -> None:
        """Initialise the coordinator with idle polling and event watermark state."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=POLL_INTERVAL_IDLE,
        )
        self.client = client
        self.auto_export = auto_export
        self.export_dir = (
            Path(export_dir)
            if export_dir is not None
            else Path(hass.config.path(*DEFAULT_EXPORT_SUBDIR))
        )
        self._previous_state: str | None = None
        self._last_live_match_id: int = 0
        self._last_event_id: int = 0
        self.reports: dict[str, str | None] = {f"{key}_md": None for key, _ in _REPORT_FILES}
        self.reports_last_exported: str | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch CHPP status, adjust polling cadence, emit live events, and run post-match export."""
        # 1. Fetch latest CHPP snapshot in executor.
        try:
            data = await self.hass.async_add_executor_job(self.client.fetch_status)
        except Exception as error:
            raise UpdateFailed(f"Error fetching Hattrick status: {error}") from error

        state = str(data.get("state", STATE_IDLE))
        next_match = data.get("next_match") or {}
        live = data.get("live") or {}

        # 2. Adapt polling cadence and emit unseen live match events.
        self._update_polling_interval(state, next_match, live)
        self._dispatch_live_events(state, live)

        # Auto-export Markdown dossiers once on LIVE -> FINISHED when opted in.
        if (
            self.auto_export
            and self._previous_state == STATE_LIVE
            and state == STATE_FINISHED
        ):
            await self._safe_export_markdown()

        self._previous_state = state
        return data

    @staticmethod
    def _live_polling_interval(live: dict[str, Any] | None) -> timedelta:
        """Sleep until `next_event_minute` during live matches, capped at `POLL_INTERVAL_LIVE_MAX`."""
        if not live:
            return POLL_INTERVAL_LIVE
        next_event = live.get("next_event_minute")
        current_minute = int(live.get("minute", 0) or 0)
        if next_event is None or int(next_event) <= current_minute:
            return POLL_INTERVAL_LIVE
        wait = timedelta(minutes=int(next_event) - current_minute)
        return min(POLL_INTERVAL_LIVE_MAX, max(POLL_INTERVAL_LIVE, wait))

    def _compute_polling_interval(
        self,
        state: str,
        next_match: dict[str, Any],
        live: dict[str, Any] | None = None,
    ) -> timedelta:
        """Compute next refresh interval: live event-aware, smart kickoff wakeup, or 6h idle."""
        if state == STATE_LIVE:
            return self._live_polling_interval(live)
        hours_until = next_match.get("hours_until")
        if state != STATE_SCHEDULED or hours_until is None:
            return POLL_INTERVAL_IDLE

        hours_float = float(hours_until)
        if hours_float <= PRE_MATCH_WINDOW_HOURS:
            return POLL_INTERVAL_LIVE

        time_to_pre_match = timedelta(hours=hours_float - PRE_MATCH_WINDOW_HOURS)
        idle_hours = POLL_INTERVAL_IDLE.total_seconds() / 3600.0
        cap = (
            POLL_INTERVAL_LINEUP_CHECK
            if not next_match.get("lineup_set") and hours_float <= idle_hours
            else POLL_INTERVAL_IDLE
        )
        return max(POLL_INTERVAL_LIVE, min(cap, time_to_pre_match))

    def _update_polling_interval(
        self,
        state: str,
        next_match: dict[str, Any],
        live: dict[str, Any] | None = None,
    ) -> None:
        """Update coordinator polling cadence based on match state and kickoff proximity."""
        target = self._compute_polling_interval(state, next_match, live)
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
                    "type": str(live.get("last_event_type", EVENT_TYPE_INFO)),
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
                "type": str(event.get("type", EVENT_TYPE_INFO)),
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

        if state != STATE_LIVE and not live.get("is_live"):
            return

        last_event_id = int(live.get("last_event_id", 0) or 0)
        # Deduplicate events already fired in previous 60s polls.
        if last_event_id <= self._last_event_id:
            return

        for payload in self._build_event_payloads(live, match_id, last_event_id):
            self.hass.bus.async_fire(EVENT_MATCH_EVENT, payload)

        self._last_event_id = last_event_id

    async def async_load_reports(self) -> None:
        """Load any previously exported Markdown dossiers from `export_dir`."""
        generated_at, reports = await self.hass.async_add_executor_job(
            _read_reports_from_dir, self.export_dir
        )
        self.reports = reports
        self.reports_last_exported = generated_at

    async def async_export_markdown(
        self, output_dir: str | Path | None = None, language: str | None = None
    ) -> dict[str, Path]:
        """Export squad and scouting Markdown dossiers in the executor."""
        target_dir = Path(output_dir) if output_dir is not None else self.export_dir
        if language is not None:
            paths = await self.hass.async_add_executor_job(
                lambda: self.client.export_markdown(target_dir, language=language)
            )
        else:
            paths = await self.hass.async_add_executor_job(
                self.client.export_markdown, target_dir
            )
        generated_at, reports = await self.hass.async_add_executor_job(
            _read_reports_from_dir, target_dir, paths
        )
        self.reports = reports
        if generated_at is not None:
            self.reports_last_exported = generated_at
        if hasattr(self, "async_update_listeners"):
            self.async_update_listeners()
        return paths

    async def _safe_export_markdown(self) -> None:
        """Run automatic post-match Markdown export without failing the poll cycle."""
        try:
            paths = await self.async_export_markdown()
            _LOGGER.info("Post-match Hattrick Markdown export written: %s", paths)
        except Exception as error:
            _LOGGER.warning("Post-match Hattrick Markdown export failed: %s", error)
