"""The Elektrobock EOB PT-WiFi integration."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, TEMP_MAX, TEMP_MIN
from .coordinator import EobPtWifiCoordinator
from .protocol import DAY_KEYS

PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]

SERVICE_SET_PROGRAM = "set_program"

SLOT_SCHEMA = vol.Schema(
    {
        vol.Required("time"): cv.string,
        vol.Required("temp"): vol.All(vol.Coerce(float), vol.Range(min=TEMP_MIN, max=TEMP_MAX)),
    }
)

SLOT_LIST_SCHEMA = vol.All(cv.ensure_list, [SLOT_SCHEMA], vol.Length(min=1, max=6))

SET_PROGRAM_SCHEMA = vol.Schema(
    {
        vol.Required("program_id"): vol.All(vol.Coerce(int), vol.Range(min=1, max=9)),
        vol.Optional("name"): vol.All(cv.string, vol.Length(min=1, max=16)),
        vol.Optional("all_days"): SLOT_LIST_SCHEMA,
        vol.Optional("weekdays"): SLOT_LIST_SCHEMA,
        vol.Optional("weekend"): SLOT_LIST_SCHEMA,
        vol.Optional("mon"): SLOT_LIST_SCHEMA,
        vol.Optional("tue"): SLOT_LIST_SCHEMA,
        vol.Optional("wed"): SLOT_LIST_SCHEMA,
        vol.Optional("thu"): SLOT_LIST_SCHEMA,
        vol.Optional("fri"): SLOT_LIST_SCHEMA,
        vol.Optional("sat"): SLOT_LIST_SCHEMA,
        vol.Optional("sun"): SLOT_LIST_SCHEMA,
        vol.Optional("device_id"): vol.Coerce(int),
    }
)


async def _async_register_services(hass: HomeAssistant) -> None:
    """Register integration-level services once."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_PROGRAM):
        return

    async def handle_set_program(call: ServiceCall) -> None:
        data = call.data
        program_id: int = data["program_id"]
        name: str | None = data.get("name")
        target_device_id: int | None = data.get("device_id")

        day_updates: dict[str, list[dict]] = {}
        if "all_days" in data:
            for d in DAY_KEYS:
                day_updates[d] = data["all_days"]
        if "weekdays" in data:
            for d in ("mon", "tue", "wed", "thu", "fri"):
                day_updates[d] = data["weekdays"]
        if "weekend" in data:
            for d in ("sat", "sun"):
                day_updates[d] = data["weekend"]
        for d in DAY_KEYS:
            if d in data:
                day_updates[d] = data[d]

        coordinators: list[EobPtWifiCoordinator] = list(hass.data.get(DOMAIN, {}).values())
        for coordinator in coordinators:
            if target_device_id is not None:
                if target_device_id in coordinator.clients:
                    await coordinator.async_set_program(
                        device_id=target_device_id,
                        program_id=program_id,
                        name=name,
                        day_updates=day_updates,
                    )
                    return
            elif coordinator.clients:
                first_id = next(iter(coordinator.clients))
                await coordinator.async_set_program(
                    device_id=first_id,
                    program_id=program_id,
                    name=name,
                    day_updates=day_updates,
                )
                return

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_PROGRAM,
        handle_set_program,
        schema=SET_PROGRAM_SCHEMA,
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Elektrobock EOB PT-WiFi from a config entry."""
    coordinator = EobPtWifiCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = coordinator

    await _async_register_services(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: EobPtWifiCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.async_shutdown()
        if not hass.data[DOMAIN] and hass.services.has_service(DOMAIN, SERVICE_SET_PROGRAM):
            hass.services.async_remove(DOMAIN, SERVICE_SET_PROGRAM)
    return unload_ok
