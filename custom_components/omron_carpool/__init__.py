"""The Omron HostLink carpool-door integration."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import DOMAIN
from .coordinator import OmronCarpoolCoordinator

PLATFORMS = [Platform.COVER, Platform.BUTTON, Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})
    coordinator = OmronCarpoolCoordinator(hass, entry.data[CONF_HOST], entry.data[CONF_PORT], entry.entry_id)
    try:
        await coordinator.async_start()
    except OSError as exc:
        raise ConfigEntryNotReady(f"cannot connect to Omron PLC at {entry.data[CONF_HOST]}:{entry.data[CONF_PORT]}: {exc}") from exc

    hass.data[DOMAIN][entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unload_ok:
        return False
    coordinator: OmronCarpoolCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
    await coordinator.async_stop()
    return True
