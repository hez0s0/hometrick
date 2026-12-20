"""Binary sensor platform exposing the HomeTrick lineup-set indicator."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity  # type: ignore
from homeassistant.config_entries import ConfigEntry  # type: ignore
from homeassistant.core import HomeAssistant  # type: ignore
from homeassistant.helpers.entity_platform import AddEntitiesCallback  # type: ignore

from .const import DOMAIN
from .coordinator import HattrickDataUpdateCoordinator
from .entity import HattrickEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up HomeTrick binary sensors from a config entry."""
    coordinator: HattrickDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([HattrickLineupSetBinarySensor(coordinator, entry)])


class HattrickLineupSetBinarySensor(HattrickEntity, BinarySensorEntity):
    """Indicates whether match orders are submitted for the next fixture."""

    _attr_name = "Lineup Set"
    _attr_icon = "mdi:clipboard-check-outline"

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialise the lineup-set binary sensor."""
        super().__init__(coordinator, entry, "lineup_set")

    @property
    def is_on(self) -> bool | None:
        """Return True if lineup is set, False if missing, or None when no match is scheduled."""
        next_match = (self.coordinator.data or {}).get("next_match")
        if not isinstance(next_match, dict):
            return None
        lineup_set = next_match.get("lineup_set")
        return None if lineup_set is None else bool(lineup_set)
