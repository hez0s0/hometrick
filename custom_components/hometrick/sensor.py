"""Sensor platform exposing `sensor.hometrick_status`."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity  # type: ignore
from homeassistant.config_entries import ConfigEntry  # type: ignore
from homeassistant.core import HomeAssistant  # type: ignore
from homeassistant.helpers.entity_platform import AddEntitiesCallback  # type: ignore
from homeassistant.helpers.update_coordinator import CoordinatorEntity  # type: ignore

from .const import DOMAIN, SENSOR_ENTITY_ID, STATE_IDLE, STATUS_ATTRIBUTES
from .coordinator import HattrickDataUpdateCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up HomeTrick sensors from a config entry."""
    coordinator: HattrickDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([HattrickStatusSensor(coordinator, entry)])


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
