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
    CONF_CCO_COVERS,
    CONF_CLOSE_RELAY,
    CONF_CONTROLLER_ID,
    CONF_COVERS,
    CONF_DIMMERS,
    CONF_FANS,
    CONF_KEYPADS,
    CONF_NUMBER,
    CONF_OPEN_RELAY,
    CONF_PULSE_WIDTH,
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
                probatio.Optional("area"): str,
            }
        ],
        probatio.Optional("covers", default=list): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
                probatio.Optional("area"): str,
            }
        ],
        probatio.Optional("cco_covers", default=list): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
                probatio.Required("open_relay"): int,
                probatio.Required("close_relay"): int,
                probatio.Optional("pulse_width", default=2): int,
                probatio.Optional("area"): str,
            }
        ],
        probatio.Optional("fans", default=list): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
                probatio.Optional("rate", default=1.0): probatio.Coerce(float),
                probatio.Optional("area"): str,
            }
        ],
        probatio.Optional("switches", default=list): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
                probatio.Optional("number", default=1): int,
                probatio.Optional("area"): str,
            }
        ],
        probatio.Optional("keypads", default=list): [
            {
                probatio.Required("name"): str,
                probatio.Required("addr"): str,
                probatio.Optional("area"): str,
                probatio.Optional("buttons", default=list): [
                    {
                        probatio.Required("name"): str,
                        probatio.Required("number"): int,
                        probatio.Optional("led", default=True): bool,
                        probatio.Optional("release_delay", default=0): probatio.Coerce(float),
                    }
                ],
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


def _ensure_brackets(addr: str) -> str:
    """Ensure address has brackets, e.g. '01:04:01' -> '[01:04:01]'."""
    addr = addr.strip()
    if not addr.startswith("["):
        addr = f"[{addr}]"
    return addr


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
    controller_id = options[CONF_CONTROLLER_ID]

    counts = {"lights": 0, "covers": 0, "cco_covers": 0, "fans": 0, "switches": 0, "keypads": 0}
    area_assignments: dict[str, str] = {}

    from .const import CONF_AREA, CONF_LED, CONF_RELEASE_DELAY

    dimmers: list[dict] = []
    for light in service_call.data.get("lights", []):
        addr = _ensure_brackets(light["addr"])
        entry_data = {
            CONF_ADDR: addr,
            CONF_NAME: light["name"],
            CONF_RATE: light.get("rate", 1.0),
        }
        if "area" in light:
            entry_data[CONF_AREA] = light["area"]
            area_assignments[addr] = light["area"]
        dimmers.append(entry_data)
        counts["lights"] += 1
    options[CONF_DIMMERS] = dimmers

    covers: list[dict] = []
    for cover in service_call.data.get("covers", []):
        addr = _ensure_brackets(cover["addr"])
        entry_data = {
            CONF_ADDR: addr,
            CONF_NAME: cover["name"],
        }
        if "area" in cover:
            entry_data[CONF_AREA] = cover["area"]
            area_assignments[addr] = cover["area"]
        covers.append(entry_data)
        counts["covers"] += 1
    options[CONF_COVERS] = covers

    cco_covers: list[dict] = []
    for cco in service_call.data.get("cco_covers", []):
        addr = _ensure_brackets(cco["addr"])
        entry_data = {
            CONF_ADDR: addr,
            CONF_NAME: cco["name"],
            CONF_OPEN_RELAY: cco["open_relay"],
            CONF_CLOSE_RELAY: cco["close_relay"],
            CONF_PULSE_WIDTH: cco.get("pulse_width", 2),
        }
        if "area" in cco:
            entry_data[CONF_AREA] = cco["area"]
            area_assignments[f"{addr}.{cco['open_relay']}"] = cco["area"]
        cco_covers.append(entry_data)
        counts["cco_covers"] += 1
    options[CONF_CCO_COVERS] = cco_covers

    fans: list[dict] = []
    for fan in service_call.data.get("fans", []):
        addr = _ensure_brackets(fan["addr"])
        entry_data = {
            CONF_ADDR: addr,
            CONF_NAME: fan["name"],
            CONF_RATE: fan.get("rate", 1.0),
        }
        if "area" in fan:
            entry_data[CONF_AREA] = fan["area"]
            area_assignments[addr] = fan["area"]
        fans.append(entry_data)
        counts["fans"] += 1
    options[CONF_FANS] = fans

    switches: list[dict] = []
    for switch in service_call.data.get("switches", []):
        addr = _ensure_brackets(switch["addr"])
        entry_data = {
            CONF_ADDR: addr,
            CONF_NAME: switch["name"],
            CONF_NUMBER: switch.get("number", 1),
        }
        if "area" in switch:
            entry_data[CONF_AREA] = switch["area"]
            area_assignments[addr] = switch["area"]
        switches.append(entry_data)
        counts["switches"] += 1
    options[CONF_SWITCHES] = switches

    keypads: list[dict] = []
    for kp in service_call.data.get("keypads", []):
        addr = _ensure_brackets(kp["addr"])
        buttons = []
        for btn in kp.get("buttons", []):
            buttons.append({
                CONF_NAME: btn["name"],
                CONF_NUMBER: btn["number"],
                CONF_LED: btn.get("led", True),
                CONF_RELEASE_DELAY: btn.get("release_delay", 0),
            })
        entry_data = {
            CONF_ADDR: addr,
            CONF_NAME: kp["name"],
            CONF_BUTTONS: buttons,
        }
        if "area" in kp:
            entry_data[CONF_AREA] = kp["area"]
            area_assignments[addr] = kp["area"]
        keypads.append(entry_data)
        counts["keypads"] += 1
    options[CONF_KEYPADS] = keypads

    hass.config_entries.async_update_entry(entry, options=options)
    _LOGGER.info("Imported devices: %s", counts)

    if area_assignments:
        import asyncio

        async def _delayed_assign() -> None:
            await asyncio.sleep(5)
            await _assign_areas(hass, controller_id, area_assignments)

        hass.async_create_task(_delayed_assign())


async def _assign_areas(
    hass: HomeAssistant, controller_id: str, area_assignments: dict[str, str]
) -> None:
    """Assign imported devices to HA areas, creating areas if needed."""
    from homeassistant.helpers import area_registry as ar, device_registry as dr

    area_reg = ar.async_get(hass)
    dev_reg = dr.async_get(hass)

    area_cache: dict[str, str] = {}
    assigned = 0
    for addr, area_name in area_assignments.items():
        if area_name not in area_cache:
            area = area_reg.async_get_area_by_name(area_name)
            if area is None:
                area = area_reg.async_create(area_name)
                _LOGGER.info("Created area: %s", area_name)
            area_cache[area_name] = area.id

        device_id = f"{controller_id}.{addr}"
        device = dev_reg.async_get_device(identifiers={(DOMAIN, device_id)})
        if device:
            dev_reg.async_update_device(device.id, area_id=area_cache[area_name])
            assigned += 1
        else:
            _LOGGER.debug("Device not yet registered for %s, skipping area", addr)

    _LOGGER.info("Assigned %d devices to areas", assigned)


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
    """Log debug info, fix missing keypad buttons, re-subscribe and test RDL."""
    hass = service_call.hass
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    for entry in entries:
        try:
            options = dict(entry.options)
            changed = False

            # Fix addresses missing brackets
            addr_fixed = 0
            for key in (CONF_DIMMERS, CONF_COVERS, CONF_CCO_COVERS, CONF_FANS, CONF_SWITCHES, CONF_KEYPADS):
                items = options.get(key, [])
                new_items = []
                for item in items:
                    item = dict(item)
                    if CONF_ADDR in item and not item[CONF_ADDR].startswith("["):
                        item[CONF_ADDR] = f"[{item[CONF_ADDR]}]"
                        addr_fixed += 1
                    new_items.append(item)
                options[key] = new_items
            if addr_fixed:
                changed = True
                _LOGGER.warning("DEBUG: fixed %d addresses missing brackets", addr_fixed)

            # Fix keypads missing buttons
            keypads = options.get(CONF_KEYPADS, [])
            btn_fixed = 0
            new_keypads = []
            for kp in keypads:
                kp = dict(kp)
                if CONF_BUTTONS not in kp:
                    kp[CONF_BUTTONS] = []
                    btn_fixed += 1
                new_keypads.append(kp)
            if btn_fixed:
                options[CONF_KEYPADS] = new_keypads
                changed = True
                _LOGGER.warning("DEBUG: fixed %d keypads missing buttons", btn_fixed)

            if changed:
                hass.config_entries.async_update_entry(entry, options=options)

            controller = entry.runtime_data.controller
            has_sock = controller._socket is not None
            _LOGGER.warning(
                "DEBUG: alive=%s running=%s socket=%s",
                controller.is_alive(), controller._running, has_sock,
            )

            if not has_sock:
                _LOGGER.warning("DEBUG: no socket, cannot test")
                continue

            _LOGGER.warning("DEBUG: re-subscribing DLMON KLMON KBMON")
            controller._send("PROMPTOFF")
            controller._send("DLMON")
            controller._send("KLMON")
            controller._send("KBMON")

            dimmers = options.get(CONF_DIMMERS, [])[:3]
            for d in dimmers:
                _LOGGER.warning("DEBUG: RDL %s", d[CONF_ADDR])
                controller._send(f"RDL, {d[CONF_ADDR]}")

            await asyncio.sleep(3)

            import select as sel
            readable, _, _ = sel.select([controller._socket], [], [], 0)
            _LOGGER.warning("DEBUG: after RDL readable=%s", bool(readable))
            if readable:
                try:
                    peek = controller._socket.recv(2048, 0x02)
                    _LOGGER.warning("DEBUG: peek %d bytes: %s", len(peek), peek[:400])
                except Exception as ex:
                    _LOGGER.warning("DEBUG: peek error: %s", ex)
            else:
                _LOGGER.warning("DEBUG: no data after 3s. Reader thread consuming? Or no response from processor.")
        except Exception as ex:
            _LOGGER.error("DEBUG: exception: %s", ex, exc_info=True)
