"""Sensor platform exposing `sensor.hometrick_status` and `sensor.hometrick_reports`."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity  # type: ignore
from homeassistant.config_entries import ConfigEntry  # type: ignore
from homeassistant.core import HomeAssistant  # type: ignore
from homeassistant.helpers.entity_platform import AddEntitiesCallback  # type: ignore
from homeassistant.helpers.update_coordinator import CoordinatorEntity  # type: ignore

from .const import (
    DOMAIN,
    REPORT_UNRECORDED_ATTRIBUTES,
    REPORTS_SENSOR_ENTITY_ID,
    SENSOR_ENTITY_ID,
    STATE_IDLE,
    STATUS_ATTRIBUTES,
)
from .coordinator import HattrickDataUpdateCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up HomeTrick sensors from a config entry."""
    coordinator: HattrickDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            HattrickStatusSensor(coordinator, entry),
            HattrickReportsSensor(coordinator, entry),
        ]
    )


class HattrickStatusSensor(CoordinatorEntity[HattrickDataUpdateCoordinator], SensorEntity):
    """Primary HomeTrick club & match status sensor (`sensor.hometrick_status`).

    Responsibilities:
    - Expose the current match state (`LIVE`, `SCHEDULED`, `FINISHED`, `IDLE`).
    - Project `STATUS_ATTRIBUTES` from coordinator data for the Lovelace dashboard.
    """

    _attr_name = "HomeTrick Status"
    _attr_icon = "mdi:soccer"

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Bind the sensor to the coordinator with a stable unique ID and entity ID."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_status"
        # Pinned to match the Lovelace dashboard card contract.
        self.entity_id = SENSOR_ENTITY_ID

    @property
    def native_value(self) -> str:
        """Return the current match state (`IDLE`, `SCHEDULED`, `LIVE`, or `FINISHED`)."""
        data = self.coordinator.data or {}
        return str(data.get("state", STATE_IDLE))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the subset of coordinator fields exposed to the dashboard."""
        data = self.coordinator.data or {}
        return {key: data.get(key) for key in STATUS_ATTRIBUTES}


class HattrickReportsSensor(CoordinatorEntity[HattrickDataUpdateCoordinator], SensorEntity):
    """Latest exported Markdown dossiers for Lovelace `markdown` cards (`sensor.hometrick_reports`)."""

    _attr_name = "HomeTrick Reports"
    _attr_icon = "mdi:file-document-outline"
    _unrecorded_attributes = REPORT_UNRECORDED_ATTRIBUTES

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Bind the reports sensor to the coordinator with a stable unique ID and entity ID."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_reports"
        self.entity_id = REPORTS_SENSOR_ENTITY_ID

    @property
    def native_value(self) -> str | None:
        """Return the latest report export timestamp (`generated_at`), or `None` before first export."""
        return self.coordinator.reports_last_exported

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return unrecorded Markdown report bodies (`squad_md`, `scouting_md`, `series_md`)."""
        return dict(self.coordinator.reports)
