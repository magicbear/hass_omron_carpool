"""Cover platform for the Omron HostLink carpool door."""
from __future__ import annotations

from homeassistant.components.cover import CoverDeviceClass, CoverEntity, CoverEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, MANUFACTURER, SIGNAL_UPDATE
from .coordinator import OmronCarpoolCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: OmronCarpoolCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([OmronCarpoolCover(coordinator, entry)])


class OmronCarpoolCover(CoverEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_device_class = CoverDeviceClass.GARAGE
    _attr_supported_features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP

    def __init__(self, coordinator: OmronCarpoolCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
            model="HostLink PLC carpool door",
            name=entry.title,
        )

    @property
    def available(self) -> bool:
        return self._coordinator.state.connected

    @property
    def is_closed(self) -> bool | None:
        return self._coordinator.state.closed

    @property
    def is_opening(self) -> bool | None:
        return bool(self._coordinator.state.raw.get("KM_UP"))

    @property
    def is_closing(self) -> bool | None:
        return bool(self._coordinator.state.raw.get("KM_DN"))

    @property
    def extra_state_attributes(self) -> dict:
        return dict(self._coordinator.state.raw)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, f"{SIGNAL_UPDATE}_{self._entry.entry_id}", self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    async def async_open_cover(self, **kwargs) -> None:
        await self._coordinator.async_send_command("open")

    async def async_close_cover(self, **kwargs) -> None:
        await self._coordinator.async_send_command("close")

    async def async_stop_cover(self, **kwargs) -> None:
        await self._coordinator.async_send_command("stop")
