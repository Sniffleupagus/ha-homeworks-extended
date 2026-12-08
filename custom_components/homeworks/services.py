"""Services for the Lutron Homeworks Series 4 and 8 integration."""

import asyncio
from enum import StrEnum
import logging
from typing import TYPE_CHECKING

import probatio

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError

from .const import (
    CONF_ADDR,
    CONF_BUTTONS,
    CONF_COVERS,
    CONF_DIMMERS,
    CONF_FANS,
    CONF_KEYPADS,
    CONF_NUMBER,
    CONF_RATE,
    CONF_SWITCHES,
    DOMAIN,
)

if TYPE_CHECKING:
    from . import HomeworksConfigEntry, HomeworksData

_LOGGER = logging.getLogger(__name__)


class HomeworksService(StrEnum):
    """Store keys for Lutron Homeworks services."""

    SEND_COMMAND = "send_command"
    IMPORT_DEVICES = "import_devices"


class HomeworksServiceArgument(StrEnum):
    """Store keys for Lutron Homeworks service arguments."""

    CONTROLLER_ID = "controller_id"
    COMMAND = "command"


SERVICE_SEND_COMMAND_SCHEMA = probatio.Schema(
    {
        probatio.Required(HomeworksServiceArgument.CONTROLLER_ID): str,
        probatio.Required(HomeworksServiceArgument.COMMAND): probatio.All(
            probatio.EnsureList(), [str]
        ),
    }
)


SERVICE_IMPORT_DEVICES_SCHEMA = probatio.Schema(
    {
        probatio.Required("lights"): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
                probatio.Optional("rate", default=1.0): probatio.Coerce(float),
            }
        ],
        probatio.Optional("covers", default=list): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
            }
        ],
        probatio.Optional("fans", default=list): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
                probatio.Optional("rate", default=1.0): probatio.Coerce(float),
            }
        ],
        probatio.Optional("switches", default=list): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
                probatio.Optional("number", default=1): int,
            }
        ],
        probatio.Optional("keypads", default=list): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
            }
        ],
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Set up services for Lutron Homeworks Series 4 and 8 integration."""

    hass.services.async_register(
        DOMAIN,
        HomeworksService.SEND_COMMAND,
        async_send_command,
        schema=SERVICE_SEND_COMMAND_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        HomeworksService.IMPORT_DEVICES,
        async_import_devices,
        schema=SERVICE_IMPORT_DEVICES_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "update_connection",
        async_update_connection,
    )
    hass.services.async_register(
        DOMAIN,
        "debug_status",
        async_debug_status,
    )


async def async_send_command(service_call: ServiceCall) -> None:
    """Send command to a controller."""

    def get_controller_ids() -> list[str]:
        """Get homeworks data for the specified controller ID."""
        return [
            entry.runtime_data.controller_id
            for entry in service_call.hass.config_entries.async_loaded_entries(DOMAIN)
        ]

    def get_homeworks_data(controller_id: str) -> HomeworksData | None:
        """Get homeworks data for the specified controller ID."""
        entry: HomeworksConfigEntry
        for entry in service_call.hass.config_entries.async_loaded_entries(DOMAIN):
            if entry.runtime_data.controller_id == controller_id:
                return entry.runtime_data
        return None

    homeworks_data = get_homeworks_data(
        service_call.data[HomeworksServiceArgument.CONTROLLER_ID]
    )
    if not homeworks_data:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_controller_id",
            translation_placeholders={
                "controller_id": service_call.data[
                    HomeworksServiceArgument.CONTROLLER_ID
                ],
                "controller_ids": ",".join(get_controller_ids()),
            },
        )

    commands = service_call.data[HomeworksServiceArgument.COMMAND]
    _LOGGER.debug("Send commands: %s", commands)
    for command in commands:
        if command.lower().startswith("delay"):
            delay = int(command.partition(" ")[2])
            _LOGGER.debug("Sleeping for %s ms", delay)
            await asyncio.sleep(delay / 1000)
        else:
            _LOGGER.debug("Sending command '%s'", command)
            await service_call.hass.async_add_executor_job(
                homeworks_data.controller._send,  # noqa: SLF001
                command,
            )


async def async_import_devices(service_call: ServiceCall) -> None:
    """Import devices in bulk into the first homeworks config entry."""
    from homeassistant.const import CONF_NAME

    hass = service_call.hass
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_controller_id",
            translation_placeholders={
                "controller_id": "none",
                "controller_ids": "",
            },
        )

    entry = entries[0]
    options = dict(entry.options)

    existing_addrs = set()
    for key in (CONF_DIMMERS, CONF_COVERS, CONF_FANS, CONF_SWITCHES, CONF_KEYPADS):
        for dev in options.get(key, []):
            existing_addrs.add(dev[CONF_ADDR])

    added = {"lights": 0, "covers": 0, "fans": 0, "switches": 0, "keypads": 0}

    dimmers = list(options.get(CONF_DIMMERS, []))
    for light in service_call.data.get("lights", []):
        if light["addr"] not in existing_addrs:
            dimmers.append({
                CONF_ADDR: light["addr"],
                CONF_NAME: light["name"],
                CONF_RATE: light.get("rate", 1.0),
            })
            existing_addrs.add(light["addr"])
            added["lights"] += 1
    options[CONF_DIMMERS] = dimmers

    covers = list(options.get(CONF_COVERS, []))
    for cover in service_call.data.get("covers", []):
        if cover["addr"] not in existing_addrs:
            covers.append({
                CONF_ADDR: cover["addr"],
                CONF_NAME: cover["name"],
            })
            existing_addrs.add(cover["addr"])
            added["covers"] += 1
    options[CONF_COVERS] = covers

    fans = list(options.get(CONF_FANS, []))
    for fan in service_call.data.get("fans", []):
        if fan["addr"] not in existing_addrs:
            fans.append({
                CONF_ADDR: fan["addr"],
                CONF_NAME: fan["name"],
                CONF_RATE: fan.get("rate", 1.0),
            })
            existing_addrs.add(fan["addr"])
            added["fans"] += 1
    options[CONF_FANS] = fans

    switches = list(options.get(CONF_SWITCHES, []))
    for switch in service_call.data.get("switches", []):
        if switch["addr"] not in existing_addrs:
            switches.append({
                CONF_ADDR: switch["addr"],
                CONF_NAME: switch["name"],
                CONF_NUMBER: switch.get("number", 1),
            })
            existing_addrs.add(switch["addr"])
            added["switches"] += 1
    options[CONF_SWITCHES] = switches

    keypads = list(options.get(CONF_KEYPADS, []))
    for kp in service_call.data.get("keypads", []):
        if kp["addr"] not in existing_addrs:
            keypads.append({
                CONF_ADDR: kp["addr"],
                CONF_NAME: kp["name"],
                CONF_BUTTONS: [],
            })
            existing_addrs.add(kp["addr"])
            added["keypads"] += 1
    options[CONF_KEYPADS] = keypads

    hass.config_entries.async_update_entry(entry, options=options)
    _LOGGER.info("Imported devices: %s", added)


async def async_update_connection(service_call: ServiceCall) -> None:
    """Update connection settings (host/port) for the first homeworks entry."""
    from homeassistant.const import CONF_HOST, CONF_PORT

    hass = service_call.hass
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_controller_id",
            translation_placeholders={"controller_id": "none", "controller_ids": ""},
        )
    entry = entries[0]
    options = dict(entry.options)
    if "host" in service_call.data:
        options[CONF_HOST] = service_call.data["host"]
    if "port" in service_call.data:
        options[CONF_PORT] = service_call.data["port"]
    hass.config_entries.async_update_entry(entry, options=options)
    _LOGGER.info("Updated connection: host=%s port=%s", options.get(CONF_HOST), options.get(CONF_PORT))


async def async_debug_status(service_call: ServiceCall) -> None:
    """Log debug info, fix missing keypad buttons, and optionally request dimmer levels."""
    from homeassistant.const import CONF_NAME

    hass = service_call.hass
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    for entry in entries:
        options = dict(entry.options)
        keypads = options.get(CONF_KEYPADS, [])
        fixed = False
        new_keypads = []
        for kp in keypads:
            if CONF_BUTTONS not in kp:
                kp = dict(kp)
                kp[CONF_BUTTONS] = []
                fixed = True
            new_keypads.append(kp)
        if fixed:
            options[CONF_KEYPADS] = new_keypads
            hass.config_entries.async_update_entry(entry, options=options)
            _LOGGER.warning("DEBUG homeworks: fixed %d keypads with missing buttons", len(new_keypads))
        controller = entry.runtime_data.controller
        _LOGGER.warning(
            "DEBUG homeworks: thread alive=%s, running=%s, socket=%s, daemon=%s",
            controller.is_alive(),
            controller._running,
            controller._socket is not None,
            controller.daemon,
        )
        if controller._socket:
            import select as sel
            readable, _, _ = sel.select([controller._socket], [], [], 0)
            _LOGGER.warning("DEBUG homeworks: socket readable=%s", bool(readable))
            if readable:
                try:
                    peek = controller._socket.recv(1024, 0x02)
                    _LOGGER.warning("DEBUG homeworks: peek %d bytes: %s", len(peek), peek[:200])
                except Exception as ex:
                    _LOGGER.warning("DEBUG homeworks: peek error: %s", ex)
            # Send DLMON to re-subscribe and RDL for a test dimmer
            _LOGGER.warning("DEBUG homeworks: re-sending DLMON and test RDL")
            controller._send("DLMON")
            controller._send("KLMON")
            controller._send("KBMON")
            # Request a known dimmer level
            for dimmer in options.get(CONF_DIMMERS, [])[:3]:
                addr = dimmer[CONF_ADDR]
                _LOGGER.warning("DEBUG homeworks: requesting RDL for %s", addr)
                controller._send(f"RDL, {addr}")
            import time
            time.sleep(2)
            readable2, _, _ = sel.select([controller._socket], [], [], 0)
            _LOGGER.warning("DEBUG homeworks: after RDL, socket readable=%s", bool(readable2))
            if readable2:
                try:
                    peek2 = controller._socket.recv(1024, 0x02)
                    _LOGGER.warning("DEBUG homeworks: after RDL peek %d bytes: %s", len(peek2), peek2[:300])
                except Exception as ex:
                    _LOGGER.warning("DEBUG homeworks: after RDL peek error: %s", ex)
