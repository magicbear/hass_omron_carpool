"""Maintenance-command buttons for the Omron HostLink carpool door.

The original `omron-carpool.py` script's `force_open`/`force_close`/
`reset` commands are maintenance-only overrides (bypassing the normal
"already running -> stop first" guard `open`/`close` apply) -- exposed as
buttons rather than folded into the `cover` entity's open/close, since
they don't fit `CoverEntity`'s standard interface.
"""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, MANUFACTURER
from .coordinator import OmronCarpoolCoordinator

_BUTTONS = (
    ButtonEntityDescription(key="force_open", translation_key="force_open"),
    ButtonEntityDescription(key="force_close", translation_key="force_close"),
    ButtonEntityDescription(key="reset", translation_key="reset"),
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: OmronCarpoolCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(OmronCarpoolButton(coordinator, entry, description) for description in _BUTTONS)


class OmronCarpoolButton(ButtonEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: OmronCarpoolCoordinator, entry: ConfigEntry, description: ButtonEntityDescription) -> None:
        self._coordinator = coordinator
        self.entity_description = description
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, manufacturer=MANUFACTURER, name=entry.title)

    @property
    def available(self) -> bool:
        return self._coordinator.state.connected

    async def async_press(self) -> None:
        await self._coordinator.async_send_command(self.entity_description.key)
