"""Support for Lutron Homeworks ceiling fans."""

import logging
import math
from typing import Any, override

from pyhomeworks.pyhomeworks import HW_LIGHT_CHANGED, Homeworks

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.percentage import (
    ordered_list_item_to_percentage,
    percentage_to_ordered_list_item,
)

from . import HomeworksConfigEntry
from .const import CONF_ADDR, CONF_AREA, CONF_CONTROLLER_ID, CONF_FANS, CONF_RATE, DOMAIN
from .entity import HomeworksEntity

_LOGGER = logging.getLogger(__name__)

# Lutron dimmer levels that correspond to fan speeds (low, medium, high)
_SPEED_LEVELS = [25, 75, 100]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeworksConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Homeworks fans."""
    controller = entry.runtime_data.controller
    controller_id = entry.options[CONF_CONTROLLER_ID]
    entities = []
    for fan_cfg in entry.options.get(CONF_FANS, []):
        entity = HomeworksFan(
            controller,
            controller_id,
            fan_cfg[CONF_ADDR],
            fan_cfg[CONF_NAME],
            fan_cfg.get(CONF_RATE, 0),
            fan_cfg.get(CONF_AREA),
        )
        entities.append(entity)
    async_add_entities(entities, True)


class HomeworksFan(HomeworksEntity, FanEntity):
    """Homeworks ceiling fan controlled via a dimmer module."""

    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )
    _attr_speed_count = len(_SPEED_LEVELS)

    def __init__(
        self,
        controller: Homeworks,
        controller_id: str,
        addr: str,
        name: str,
        rate: float,
        area: str | None = None,
    ) -> None:
        """Create device with Addr, name, and rate."""
        super().__init__(controller, controller_id, addr, 0, None)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{controller_id}.{addr}")},
            name=name,
            suggested_area=area,
            manufacturer="Lutron",
            model="Fan",
        )
        self._rate = rate
        self._level = 0

    @override
    async def async_added_to_hass(self) -> None:
        """Call when entity is added to hass."""
        signal = f"homeworks_entity_{self._controller_id}_{self._addr}"
        _LOGGER.debug("connecting %s", signal)
        self.async_on_remove(
            async_dispatcher_connect(self.hass, signal, self._update_callback)
        )
        self._controller.request_dimmer_level(self._addr)

    @override
    def turn_on(self, percentage: int | None = None, **kwargs: Any) -> None:
        """Turn on the fan."""
        if percentage is None:
            percentage = 100
        self.set_percentage(percentage)

    @override
    def turn_off(self, **kwargs: Any) -> None:
        """Turn off the fan."""
        self._controller.fade_dim(0, self._rate, 0, self._addr)

    @override
    def set_percentage(self, percentage: int) -> None:
        """Set the fan speed percentage."""
        if percentage == 0:
            self.turn_off()
            return
        lutron_level = percentage_to_ordered_list_item(_SPEED_LEVELS, percentage)
        self._controller.fade_dim(float(lutron_level), self._rate, 0, self._addr)

    @property
    @override
    def is_on(self) -> bool:
        """Return if the fan is on."""
        return self._level > 0

    @property
    @override
    def percentage(self) -> int | None:
        """Return the current speed percentage."""
        if self._level == 0:
            return 0
        closest = min(_SPEED_LEVELS, key=lambda s: abs(s - self._level))
        return ordered_list_item_to_percentage(_SPEED_LEVELS, closest)

    @callback
    def _update_callback(self, msg_type: str, values: list[Any]) -> None:
        """Process device specific messages."""
        if msg_type == HW_LIGHT_CHANGED:
            self._level = values[1]
            self.async_write_ha_state()
