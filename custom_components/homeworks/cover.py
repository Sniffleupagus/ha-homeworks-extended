"""Support for Lutron Homeworks Sivoia shades."""

import logging
from typing import Any, override

from pyhomeworks.pyhomeworks import HW_SCENE_CHANGED, Homeworks

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HomeworksConfigEntry
from .const import (
    CONF_ADDR,
    CONF_CCO_COVERS,
    CONF_CLOSE_RELAY,
    CONF_CONTROLLER_ID,
    CONF_COVERS,
    CONF_OPEN_RELAY,
    CONF_PULSE_WIDTH,
    DOMAIN,
)
from .entity import HomeworksEntity

_LOGGER = logging.getLogger(__name__)

# Sivoia scene commands mapped to cover position (0=closed, 100=open)
_SCENE_TO_POSITION: dict[str, int] = {
    "C": 0,
    "3": 25,
    "2": 50,
    "1": 75,
    "o": 100,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeworksConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Homeworks covers."""
    controller = entry.runtime_data.controller
    controller_id = entry.options[CONF_CONTROLLER_ID]
    entities = []
    for cover_cfg in entry.options.get(CONF_COVERS, []):
        entity = HomeworksCover(
            controller,
            controller_id,
            cover_cfg[CONF_ADDR],
            cover_cfg[CONF_NAME],
        )
        entities.append(entity)
    for cco_cfg in entry.options.get(CONF_CCO_COVERS, []):
        entity = HomeworksCCOCover(
            controller,
            controller_id,
            cco_cfg[CONF_ADDR],
            cco_cfg[CONF_NAME],
            cco_cfg[CONF_OPEN_RELAY],
            cco_cfg[CONF_CLOSE_RELAY],
            cco_cfg[CONF_PULSE_WIDTH],
        )
        entities.append(entity)
    async_add_entities(entities, True)


class HomeworksCover(HomeworksEntity, CoverEntity):
    """Homeworks Sivoia shade."""

    _attr_device_class = CoverDeviceClass.SHADE
    _attr_supported_features = (
        CoverEntityFeature.OPEN
        | CoverEntityFeature.CLOSE
        | CoverEntityFeature.STOP
    )

    def __init__(
        self,
        controller: Homeworks,
        controller_id: str,
        addr: str,
        name: str,
    ) -> None:
        """Create device with Addr and name."""
        super().__init__(controller, controller_id, addr, 0, None)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{controller_id}.{addr}")},
            name=name,
            manufacturer="Lutron",
            model="Sivoia Shade",
        )
        self._position: int | None = None
        self._is_moving = False

    @override
    async def async_added_to_hass(self) -> None:
        """Call when entity is added to hass."""
        signal = f"homeworks_entity_{self._controller_id}_{self._addr}"
        _LOGGER.debug("connecting %s", signal)
        self.async_on_remove(
            async_dispatcher_connect(self.hass, signal, self._update_callback)
        )
        self._controller.request_sivoia_scene(self._addr)

    @override
    def open_cover(self, **kwargs: Any) -> None:
        """Open the cover."""
        self._controller.select_sivoia_scene(self._addr, "o")

    @override
    def close_cover(self, **kwargs: Any) -> None:
        """Close the cover."""
        self._controller.select_sivoia_scene(self._addr, "C")

    @override
    def stop_cover(self, **kwargs: Any) -> None:
        """Stop the cover."""
        self._controller.select_sivoia_scene(self._addr, "S")

    @property
    @override
    def current_cover_position(self) -> int | None:
        """Return current position."""
        return self._position

    @property
    @override
    def is_closed(self) -> bool | None:
        """Return if the cover is closed."""
        if self._position is None:
            return None
        return self._position == 0

    @property
    @override
    def is_opening(self) -> bool:
        """Return if the cover is opening."""
        return self._is_moving and self._position is not None and self._position < 100

    @property
    @override
    def is_closing(self) -> bool:
        """Return if the cover is closing."""
        return self._is_moving and self._position is not None and self._position > 0

    @callback
    def _update_callback(self, msg_type: str, values: list[Any]) -> None:
        """Process device specific messages."""
        if msg_type == HW_SCENE_CHANGED:
            scene_cmd = values[1]
            status = values[2]

            self._is_moving = status == "MOVING"

            if scene_cmd in _SCENE_TO_POSITION:
                self._position = _SCENE_TO_POSITION[scene_cmd]

            self.async_write_ha_state()


class HomeworksCCOCover(HomeworksEntity, CoverEntity):
    """Homeworks CCO relay cover (Velux skylight / motorized shade via CCOPULSE)."""

    _attr_device_class = CoverDeviceClass.SHADE
    _attr_supported_features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE
    _attr_assumed_state = True

    def __init__(
        self,
        controller: Homeworks,
        controller_id: str,
        addr: str,
        name: str,
        open_relay: int,
        close_relay: int,
        pulse_width: int,
    ) -> None:
        """Create CCO cover with address, relay numbers, and pulse width."""
        super().__init__(controller, controller_id, addr, open_relay, None)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{controller_id}.{addr}.{open_relay}")},
            name=name,
            manufacturer="Lutron",
            model="CCO Cover",
        )
        self._open_relay = open_relay
        self._close_relay = close_relay
        self._pulse_width = pulse_width
        self._is_closed: bool | None = None

    @override
    def open_cover(self, **kwargs: Any) -> None:
        """Open the cover by pulsing the open relay."""
        self._controller.cco_pulse(self._addr, self._open_relay, self._pulse_width)
        self._is_closed = False
        self.schedule_update_ha_state()

    @override
    def close_cover(self, **kwargs: Any) -> None:
        """Close the cover by pulsing the close relay."""
        self._controller.cco_pulse(self._addr, self._close_relay, self._pulse_width)
        self._is_closed = True
        self.schedule_update_ha_state()

    @property
    @override
    def is_closed(self) -> bool | None:
        """Return if the cover is closed."""
        return self._is_closed
