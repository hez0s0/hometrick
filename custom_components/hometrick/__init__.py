"""HomeTrick HACS integration entry point.

Top-level imports stay free of Home Assistant modules so standalone CLI scripts
can import `custom_components.hometrick.client` without Home Assistant installed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .client import DEFAULT_TIMEZONE, HattrickClient, default_proxy_url
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_ACCESS_TOKEN_SECRET,
    CONF_AUTO_EXPORT,
    CONF_CONSUMER_KEY,
    CONF_CONSUMER_SECRET,
    CONF_PROXY_URL,
    CONF_TEAM_ID,
    DOMAIN,
    PLATFORMS,
    SERVICE_EXPORT_MARKDOWN,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry  # type: ignore
    from homeassistant.core import HomeAssistant, ServiceCall  # type: ignore


async def _async_handle_export_markdown(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle the hometrick.export_markdown service call."""
    data = call.data or {}
    output_dir = data.get("output_dir")
    target_team_id = data.get("team_id")
    language = data.get("language")
    target_id_int = int(target_team_id) if target_team_id else None
    for coordinator in hass.data.get(DOMAIN, {}).values():
        if target_id_int is not None and coordinator.client.team_id != target_id_int:
            continue
        await coordinator.async_export_markdown(output_dir=output_dir, language=language)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up HomeTrick from a config entry."""
    from .coordinator import HattrickDataUpdateCoordinator

    data = entry.data
    timezone_name = getattr(hass.config, "time_zone", None) or DEFAULT_TIMEZONE
    proxy_url = str(data.get(CONF_PROXY_URL, "") or "").strip()
    consumer_key = str(data.get(CONF_CONSUMER_KEY, "") or "").strip()
    consumer_secret = str(data.get(CONF_CONSUMER_SECRET, "") or "").strip()
    if not proxy_url and not (consumer_key and consumer_secret):
        proxy_url = default_proxy_url()

    client = HattrickClient(
        consumer_key=consumer_key,
        consumer_secret=consumer_secret,
        access_token=data[CONF_ACCESS_TOKEN],
        access_token_secret=data[CONF_ACCESS_TOKEN_SECRET],
        team_id=data.get(CONF_TEAM_ID),
        timezone_name=timezone_name,
        proxy_url=proxy_url,
    )
    options = getattr(entry, "options", None) or {}
    auto_export = bool(options.get(CONF_AUTO_EXPORT, data.get(CONF_AUTO_EXPORT, False)))
    coordinator = HattrickDataUpdateCoordinator(hass, client, auto_export=auto_export)
    await coordinator.async_config_entry_first_refresh()
    await coordinator.async_load_reports()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if hasattr(entry, "async_on_unload") and hasattr(entry, "add_update_listener"):
        entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    if not hass.services.has_service(DOMAIN, SERVICE_EXPORT_MARKDOWN):

        async def _service_handler(call: ServiceCall) -> None:
            await _async_handle_export_markdown(hass, call)

        hass.services.async_register(
            DOMAIN, SERVICE_EXPORT_MARKDOWN, _service_handler
        )

    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload HomeTrick when integration options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a HomeTrick config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        domain_data: dict[str, Any] = hass.data.get(DOMAIN, {})
        domain_data.pop(entry.entry_id, None)
        if not domain_data and hass.services.has_service(DOMAIN, SERVICE_EXPORT_MARKDOWN):
            hass.services.async_remove(DOMAIN, SERVICE_EXPORT_MARKDOWN)
    return unload_ok
