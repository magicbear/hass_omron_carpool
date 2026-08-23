"""Diagnostic sensors for the Omron HostLink carpool door."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, MANUFACTURER, SIGNAL_UPDATE
from .coordinator import OmronCarpoolCoordinator

_ERROR_STATUS = SensorEntityDescription(
    key="error_status",
    translation_key="error_status",
    entity_category=EntityCategory.DIAGNOSTIC,
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: OmronCarpoolCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([OmronCarpoolErrorStatusSensor(coordinator, entry)])


class OmronCarpoolErrorStatusSensor(SensorEntity):
    _attr_has_entity_name = True
    entity_description = _ERROR_STATUS

    def __init__(self, coordinator: OmronCarpoolCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_error_status"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, manufacturer=MANUFACTURER, name=entry.title)

    @property
    def available(self) -> bool:
        return self._coordinator.state.connected

    @property
    def native_value(self) -> str | None:
        return self._coordinator.state.error_status_str or None

    @property
    def extra_state_attributes(self) -> dict:
        return {"error_code": self._coordinator.state.error_code}

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, f"{SIGNAL_UPDATE}_{self._coordinator.entry_id}", self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
