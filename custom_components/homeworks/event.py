"""Support for Lutron Homeworks keypad button events."""

from typing import Any, override

from pyhomeworks.pyhomeworks import (
    HW_BUTTON_DOUBLE_TAP,
    HW_BUTTON_HOLD,
    HW_BUTTON_PRESSED,
    HW_BUTTON_RELEASED,
    Homeworks,
)

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HomeworksConfigEntry
from .const import (
    CONF_ADDR,
    CONF_AREA,
    CONF_BUTTONS,
    CONF_CONTROLLER_ID,
    CONF_KEYPADS,
    CONF_NUMBER,
    DOMAIN,
)
from .util import calculate_unique_id

EVENT_PRESS = "press"
EVENT_RELEASE = "release"
EVENT_HOLD = "hold"
EVENT_DOUBLE_TAP = "double_tap"

HW_TO_EVENT = {
    HW_BUTTON_PRESSED: EVENT_PRESS,
    HW_BUTTON_RELEASED: EVENT_RELEASE,
    HW_BUTTON_HOLD: EVENT_HOLD,
    HW_BUTTON_DOUBLE_TAP: EVENT_DOUBLE_TAP,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeworksConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Homeworks button event entities."""
    controller = entry.runtime_data.controller
    controller_id = entry.options[CONF_CONTROLLER_ID]
    entities = []
    for keypad in entry.options.get(CONF_KEYPADS, []):
        for button in keypad.get(CONF_BUTTONS, []):
            entity = HomeworksButtonEvent(
                controller,
                controller_id,
                keypad[CONF_ADDR],
                keypad[CONF_NAME],
                button[CONF_NAME],
                button[CONF_NUMBER],
                keypad.get(CONF_AREA),
            )
            entities.append(entity)
    async_add_entities(entities, True)


class HomeworksButtonEvent(EventEntity):
    """Event entity for a physical keypad button press."""

    _attr_has_entity_name = True
    _attr_device_class = EventDeviceClass.BUTTON
    _attr_event_types = [EVENT_PRESS, EVENT_RELEASE, EVENT_HOLD, EVENT_DOUBLE_TAP]
    _attr_should_poll = False
    _attr_icon = "mdi:gesture-tap-button"

    def __init__(
        self,
        controller: Homeworks,
        controller_id: str,
        addr: str,
        keypad_name: str,
        button_name: str,
        button_number: int,
        area: str | None = None,
    ) -> None:
        """Initialize the button event entity."""
        self._controller = controller
        self._controller_id = controller_id
        self._addr = addr
        self._idx = button_number
        self._attr_name = button_name
        self._attr_unique_id = calculate_unique_id(controller_id, addr, button_number)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{controller_id}.{addr}")},
            name=keypad_name,
            suggested_area=area,
            manufacturer="Lutron",
            model="Keypad",
        )
        self._attr_extra_state_attributes = {"homeworks_address": self._addr}

    @override
    async def async_added_to_hass(self) -> None:
        """Subscribe to dispatcher signals for this keypad address."""
        signal = f"homeworks_entity_{self._controller_id}_{self._addr}"
        self.async_on_remove(
            async_dispatcher_connect(self.hass, signal, self._update_callback)
        )

    @callback
    def _update_callback(self, msg_type: str, values: list[Any]) -> None:
        """Handle button events from the Homeworks controller."""
        event_type = HW_TO_EVENT.get(msg_type)
        if event_type is None:
            return
        if values[1] != self._idx:
            return
        self._trigger_event(event_type)
        self.async_write_ha_state()
