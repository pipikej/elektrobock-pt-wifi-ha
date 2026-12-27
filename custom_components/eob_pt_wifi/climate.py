"""Climate platform for Elektrobock EOB PT-WiFi (BT725 WiFi)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import EobDeviceInfo
from .const import DOMAIN, MANUFACTURER, TEMP_MAX, TEMP_MIN, TEMP_STEP
from .coordinator import EobPtWifiCoordinator
from .protocol import DeviceState, get_scheduled_temp

HVAC_TO_EOB_MODE = {
    HVACMode.AUTO: "auto",
    HVACMode.HEAT: "manu",
    HVACMode.OFF: "off",
}

EOB_TO_HVAC_MODE = {
    "auto": HVACMode.AUTO,
    "manu": HVACMode.HEAT,
    "off": HVACMode.OFF,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up EOB PT-WiFi climate entities."""
    coordinator: EobPtWifiCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        EobPtWifiClimate(coordinator, device)
        for device in coordinator.devices.values()
    ]
    async_add_entities(entities)


class EobPtWifiClimate(CoordinatorEntity[EobPtWifiCoordinator], ClimateEntity):
    """Representation of an Elektrobock BT725 / PT-WiFi thermostat."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = TEMP_MIN
    _attr_max_temp = TEMP_MAX
    _attr_target_temperature_step = TEMP_STEP
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator: EobPtWifiCoordinator, device: EobDeviceInfo) -> None:
        super().__init__(coordinator)
        self._device = device
        self._attr_unique_id = f"eob_pt_wifi_{device.uid_str}_climate"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device.uid_str)},
            name=device.name,
            manufacturer=MANUFACTURER,
            model=f"BT725 WiFi (type {device.device_type})",
            sw_version=device.firmware,
        )

    @property
    def _state(self) -> DeviceState | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._device.device_id)

    @property
    def current_temperature(self) -> float | None:
        state = self._state
        return state.status.current_temp if state and state.status else None

    @property
    def target_temperature(self) -> float | None:
        state = self._state
        return state.status.target_temp if state and state.status else None

    @property
    def hvac_mode(self) -> HVACMode | None:
        state = self._state
        if not state or not state.status:
            return None
        return EOB_TO_HVAC_MODE.get(state.status.mode, HVACMode.AUTO)

    @property
    def hvac_action(self) -> HVACAction | None:
        state = self._state
        if not state or not state.status:
            return None
        if state.status.mode == "off":
            return HVACAction.OFF
        return HVACAction.HEATING if state.status.is_heating else HVACAction.IDLE

    def _program_label(self, prog_id: int) -> str:
        state = self._state
        name = state.programs.get(prog_id) if state else None
        return f"{prog_id}: {name}" if name else f"{prog_id}: Program {prog_id}"

    @property
    def preset_modes(self) -> list[str]:
        return [self._program_label(i) for i in range(1, 10)]

    @property
    def preset_mode(self) -> str | None:
        state = self._state
        if not state or not state.status:
            return None
        return self._program_label(state.status.program_id)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        state = self._state
        if not state or not state.status:
            return {}
        st = state.status
        active_sched = state.program_schedules.get(st.program_id)
        return {
            "program_id": st.program_id,
            "program_name": state.programs.get(st.program_id),
            "active_program_schedule": active_sched.to_dict()["days"] if active_sched else None,
            "all_programs": {
                pid: prog.to_dict() for pid, prog in sorted(state.program_schedules.items())
            },
            "is_temp_override": st.is_temp_override,
            "aux_temp": st.aux_temp,
            "firmware": state.firmware or self._device.firmware,
            "raw_status_hex": st.raw_hex,
        }

    def _scheduled_temp_for(self, prog_id: int, fallback: float) -> float:
        """Look up the current scheduled temperature for `prog_id` to avoid '*' override."""
        state = self._state
        if state:
            prog = state.program_schedules.get(prog_id)
            if prog is not None:
                sched_temp = get_scheduled_temp(prog, dt_util.now())
                if sched_temp is not None:
                    return sched_temp
        return fallback

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is None:
            return
        state = self._state
        prog_id = state.status.program_id if state and state.status else 1
        mode = state.status.mode if state and state.status else "auto"
        write_mode = "manu_temp" if mode in ("manu", "off") else "auto"
        await self.coordinator.async_set_control(
            self._device.device_id,
            program_id=prog_id,
            mode=write_mode,
            target_temp=float(temp),
        )

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        eob_mode = HVAC_TO_EOB_MODE.get(hvac_mode)
        if eob_mode is None:
            return
        state = self._state
        prog_id = state.status.program_id if state and state.status else 1
        fallback_temp = state.status.target_temp if state and state.status else 20.0
        target_temp = (
            self._scheduled_temp_for(prog_id, fallback_temp)
            if eob_mode == "auto"
            else fallback_temp
        )
        await self.coordinator.async_set_control(
            self._device.device_id,
            program_id=prog_id,
            mode=eob_mode,
            target_temp=target_temp,
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        try:
            prog_id = int(preset_mode.split(":", 1)[0].strip())
        except (ValueError, IndexError):
            return
        state = self._state
        fallback_temp = state.status.target_temp if state and state.status else 20.0
        target_temp = self._scheduled_temp_for(prog_id, fallback_temp)
        await self.coordinator.async_set_control(
            self._device.device_id,
            program_id=prog_id,
            mode="auto",
            target_temp=target_temp,
        )

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.AUTO)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)
