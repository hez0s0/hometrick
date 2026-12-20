"""Sensor platform exposing HomeTrick club, match, economy, and report entities."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (  # type: ignore
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry  # type: ignore
from homeassistant.core import HomeAssistant  # type: ignore
from homeassistant.helpers.entity_platform import AddEntitiesCallback  # type: ignore

from .const import (
    DOMAIN,
    MATCH_STATUS_ATTRIBUTES,
    MATCH_STATUS_OPTIONS,
    MATCH_STATUS_UNRECORDED_ATTRIBUTES,
    REPORT_UNRECORDED_ATTRIBUTES,
    STATE_IDLE,
)
from .coordinator import HattrickDataUpdateCoordinator
from .entity import HattrickEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up HomeTrick sensors from a config entry."""
    coordinator: HattrickDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            HattrickMatchStatusSensor(coordinator, entry),
            HattrickNextKickoffSensor(coordinator, entry),
            HattrickCashSensor(coordinator, entry),
            HattrickLeaguePositionSensor(coordinator, entry),
            HattrickReportsSensor(coordinator, entry),
        ]
    )


class HattrickMatchStatusSensor(HattrickEntity, SensorEntity):
    """Primary HomeTrick match status sensor with unrecorded dashboard payload blobs."""

    _attr_name = "Match Status"
    _attr_icon = "mdi:soccer"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = MATCH_STATUS_OPTIONS
    _unrecorded_attributes = MATCH_STATUS_UNRECORDED_ATTRIBUTES

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialise the match status sensor."""
        super().__init__(coordinator, entry, "match_status")

    @property
    def native_value(self) -> str:
        """Return the current match state (`IDLE`, `SCHEDULED`, `LIVE`, or `FINISHED`)."""
        data = self.coordinator.data or {}
        return str(data.get("state", STATE_IDLE))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return match, training, and league table fields for Lovelace cards."""
        data = self.coordinator.data or {}
        return {key: data.get(key) for key in MATCH_STATUS_ATTRIBUTES}


class HattrickNextKickoffSensor(HattrickEntity, SensorEntity):
    """Timestamp sensor for the next scheduled match kickoff."""

    _attr_name = "Next Kickoff"
    _attr_icon = "mdi:calendar-clock"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialise the next kickoff timestamp sensor."""
        super().__init__(coordinator, entry, "next_kickoff")

    @property
    def native_value(self) -> datetime | None:
        """Return timezone-aware kickoff datetime, or None if no match is scheduled."""
        next_match = (self.coordinator.data or {}).get("next_match")
        if not isinstance(next_match, dict):
            return None
        raw_kickoff = next_match.get("kickoff")
        if not raw_kickoff:
            return None
        try:
            parsed = datetime.fromisoformat(str(raw_kickoff))
        except ValueError:
            return None
        return parsed if parsed.tzinfo is not None else None


class HattrickCashSensor(HattrickEntity, SensorEntity):
    """Monetary sensor tracking club cash balance with expected cash and weekly net."""

    _attr_name = "Cash"
    _attr_icon = "mdi:cash-multiple"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "EUR"

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialise the club cash sensor."""
        super().__init__(coordinator, entry, "cash")

    @property
    def native_value(self) -> int | float | None:
        """Return current club cash balance in EUR."""
        return (self.coordinator.data or {}).get("cash_eur")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return expected cash and weekly net balance in EUR."""
        data = self.coordinator.data or {}
        return {
            "expected_cash_eur": data.get("expected_cash_eur"),
            "weekly_net_eur": data.get("weekly_net_eur"),
        }


class HattrickLeaguePositionSensor(HattrickEntity, SensorEntity):
    """Measurement sensor tracking league rank with club spirit, confidence, and fan mood."""

    _attr_name = "League Position"
    _attr_icon = "mdi:trophy"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialise the league position sensor."""
        super().__init__(coordinator, entry, "league_position")

    @property
    def native_value(self) -> int | None:
        """Return current league table position."""
        return (self.coordinator.data or {}).get("league_position")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return series name and club morale indicators."""
        data = self.coordinator.data or {}
        return {
            "series_name": data.get("series_name"),
            "team_spirit": data.get("team_spirit"),
            "confidence": data.get("confidence"),
            "fan_mood": data.get("fan_mood"),
        }


class HattrickReportsSensor(HattrickEntity, SensorEntity):
    """Latest exported Markdown dossiers for Lovelace `markdown` cards."""

    _attr_name = "Reports"
    _attr_icon = "mdi:file-document-outline"
    _unrecorded_attributes = REPORT_UNRECORDED_ATTRIBUTES

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialise the reports sensor."""
        super().__init__(coordinator, entry, "reports")

    @property
    def native_value(self) -> str | None:
        """Return the latest report export timestamp (`generated_at`), or `None` before first export."""
        return self.coordinator.reports_last_exported

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return unrecorded Markdown report bodies (`squad_md`, `scouting_md`, `series_md`)."""
        return dict(self.coordinator.reports)
