"""Sensor platform exposing `sensor.hometrick_status`."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity  # type: ignore
from homeassistant.config_entries import ConfigEntry  # type: ignore
from homeassistant.core import HomeAssistant  # type: ignore
from homeassistant.helpers.entity_platform import AddEntitiesCallback  # type: ignore
from homeassistant.helpers.update_coordinator import CoordinatorEntity  # type: ignore

from .const import DOMAIN, STATUS_ATTRIBUTES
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
    """Primary HomeTrick club & match status sensor (`sensor.hometrick_status`)."""

    _attr_name = "HomeTrick Status"
    _attr_icon = "mdi:soccer"

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_status"
        # Pinned to match the Lovelace dashboard card contract.
        self.entity_id = "sensor.hometrick_status"

    @property
    def native_value(self) -> str:
        data = self.coordinator.data or {}
        return str(data.get("state", "IDLE"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        return {key: data.get(key) for key in STATUS_ATTRIBUTES}
