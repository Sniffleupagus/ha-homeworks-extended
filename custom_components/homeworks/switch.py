"""Support for Lutron Homeworks CCO relay outputs."""

import logging
from typing import Any, override

from pyhomeworks.pyhomeworks import Homeworks

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HomeworksConfigEntry
from .const import CONF_ADDR, CONF_CONTROLLER_ID, CONF_NUMBER, CONF_SWITCHES, DOMAIN
from .entity import HomeworksEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeworksConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Homeworks switches."""
    controller = entry.runtime_data.controller
    controller_id = entry.options[CONF_CONTROLLER_ID]
    entities = []
    for switch_cfg in entry.options.get(CONF_SWITCHES, []):
        entity = HomeworksSwitch(
            controller,
            controller_id,
            switch_cfg[CONF_ADDR],
            switch_cfg[CONF_NAME],
            switch_cfg[CONF_NUMBER],
        )
        entities.append(entity)
    async_add_entities(entities, True)


class HomeworksSwitch(HomeworksEntity, SwitchEntity):
    """Homeworks CCO relay output.

    The HWI protocol provides no state feedback for CCO relays,
    so this uses assumed state.
    """

    _attr_assumed_state = True

    def __init__(
        self,
        controller: Homeworks,
        controller_id: str,
        addr: str,
        name: str,
        relay: int,
    ) -> None:
        """Create device with Addr, name, and relay number."""
        super().__init__(controller, controller_id, addr, relay, None)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{controller_id}.{addr}")},
            name=name,
            manufacturer="Lutron",
            model="CCO Relay",
        )
        self._relay = relay
        self._is_on = False

    @override
    def turn_on(self, **kwargs: Any) -> None:
        """Close the relay."""
        self._controller.cco_close(self._addr, self._relay)
        self._is_on = True
        self.schedule_update_ha_state()

    @override
    def turn_off(self, **kwargs: Any) -> None:
        """Open the relay."""
        self._controller.cco_open(self._addr, self._relay)
        self._is_on = False
        self.schedule_update_ha_state()

    @property
    @override
    def is_on(self) -> bool:
        """Return if the relay is closed."""
        return self._is_on
