"""Safety/diagnostic binary sensors for the Omron HostLink carpool door.

These surface fields that `omron-carpool.py`'s original JSON status dict
already carried (see coordinator.py's module docstring) but that only
reached HomePanel's generic status blob -- never their own dashboard
widgets or automation-friendly entities. Polarity for each is taken
verbatim from that script's inline comments (which document the real
PLC's io wiring), not re-derived, since guessing wrong on a safety signal
for a real mechanical door is worse than leaving it alone.
"""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, MANUFACTURER, SIGNAL_UPDATE
from .coordinator import OmronCarpoolCoordinator


@dataclass(frozen=True, kw_only=True)
class _Desc(BinarySensorEntityDescription):
    # raw[key] -> is_on, per the original script's documented bit polarity
    is_on_fn: object = None


def _phl_bit(index: int):
    return lambda raw: raw.get("PHL", [1, 1, 1, 1])[index] == 0


# 4 individual infrared/photoelectric beam sensors -- matches
# HomePanel's own frontend widget (src/app/hp.status/hp.state/
# hp.state.door.ts), which renders `status.PHL` as 4 separate
# green(1)/red(0) dots rather than a single combined flag. The earlier
# single `IRProtect` AND-reduce (kept in `state.raw` for parity, just not
# surfaced as its own entity anymore) was never actually shown anywhere
# in HomePanel's own UI -- these 4 are the real reference behavior.
_PHL_SENSORS = tuple(
    _Desc(
        key=f"PHL_{i + 1}",
        translation_key=f"infrared_beam_{i + 1}",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=_phl_bit(i),
    )
    for i in range(4)
)

_SENSORS = _PHL_SENSORS + (
    # error_status: 0 = no error (see coordinator._ERROR_CODE_MAP for the
    # 1-12 fault codes this mirrors).
    _Desc(
        key="fault",
        translation_key="fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda raw: bool(raw.get("error_status")),
    ),
    # 热继电器 (thermal overload relay): "1 未触发 0 触发" -- tripped when 0.
    _Desc(
        key="heat_contact",
        translation_key="heat_relay_tripped",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda raw: raw.get("heat_contact") == 0,
    ),
    # 应急开关 (emergency stop): "1 未触发 0 触发" -- pressed when 0.
    _Desc(
        key="emergency",
        translation_key="emergency_stop",
        device_class=BinarySensorDeviceClass.SAFETY,
        is_on_fn=lambda raw: raw.get("emergency") == 0,
    ),
    # 松链检测 (chain slack detection): "1 正常 0 异常" -- abnormal when 0.
    _Desc(
        key="SL",
        translation_key="chain_slack",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda raw: raw.get("SL") == 0,
    ),
    # 上下限位保护 (upper/lower limit-switch protection): "1 正常 0 异常".
    _Desc(
        key="LSC",
        translation_key="limit_switch_protection",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda raw: raw.get("LSC") == 0,
    ),
    # 相序保护 (phase-sequence protection): "1 正常 0 保护" (0 = tripped/protecting).
    _Desc(
        key="KA",
        translation_key="phase_protection",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda raw: raw.get("KA") == 0,
    ),
    # Warning light/sound are PLC control outputs (not sensor inputs) --
    # 1 = actively driven on.
    _Desc(
        key="WARNING_LIGHT",
        translation_key="warning_light",
        device_class=BinarySensorDeviceClass.LIGHT,
        is_on_fn=lambda raw: bool(raw.get("WARNING_LIGHT")),
    ),
    _Desc(
        key="WARNING_SOUND",
        translation_key="warning_sound",
        device_class=BinarySensorDeviceClass.SOUND,
        is_on_fn=lambda raw: bool(raw.get("WARNING_SOUND")),
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: OmronCarpoolCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(OmronCarpoolBinarySensor(coordinator, entry, description) for description in _SENSORS)


class OmronCarpoolBinarySensor(BinarySensorEntity):
    _attr_has_entity_name = True
    entity_description: _Desc

    def __init__(self, coordinator: OmronCarpoolCoordinator, entry: ConfigEntry, description: _Desc) -> None:
        self._coordinator = coordinator
        self.entity_description = description
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, manufacturer=MANUFACTURER, name=entry.title)

    @property
    def available(self) -> bool:
        return self._coordinator.state.connected

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.is_on_fn(self._coordinator.state.raw)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, f"{SIGNAL_UPDATE}_{self._coordinator.entry_id}", self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
