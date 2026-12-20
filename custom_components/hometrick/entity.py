"""Shared Home Assistant entity base and Club device metadata for HomeTrick."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry  # type: ignore
from homeassistant.helpers.device_registry import DeviceInfo  # type: ignore
from homeassistant.helpers.update_coordinator import CoordinatorEntity  # type: ignore

from .const import CONF_TEAM_ID, CONF_TEAM_NAME, DOMAIN
from .coordinator import HattrickDataUpdateCoordinator


class HattrickEntity(CoordinatorEntity[HattrickDataUpdateCoordinator]):
    """Base entity binding HomeTrick entities to a single Club device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: HattrickDataUpdateCoordinator,
        entry: ConfigEntry,
        key: str,
    ) -> None:
        """Bind entity to the coordinator, club device, and stable unique ID."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        entry_data = getattr(entry, "data", None) or {}
        coordinator_data = coordinator.data or {}
        team_id = entry_data.get(CONF_TEAM_ID) or coordinator_data.get("team_id") or entry.entry_id
        team_name = (
            entry_data.get(CONF_TEAM_NAME)
            or coordinator_data.get("team_name")
            or getattr(entry, "title", None)
            or f"Team {team_id}"
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(team_id))},
            name=str(team_name),
            manufacturer="Hattrick",
            model="Hattrick Club",
        )
