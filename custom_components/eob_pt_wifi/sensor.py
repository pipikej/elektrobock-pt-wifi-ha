"""Sensor platform for Elektrobock EOB PT-WiFi."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import EobDeviceInfo
from .const import DOMAIN, MANUFACTURER
from .coordinator import EobPtWifiCoordinator
from .protocol import DeviceState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up EOB PT-WiFi sensors."""
    coordinator: EobPtWifiCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = []
    for device in coordinator.devices.values():
        entities.extend(
            [
                EobCurrentTempSensor(coordinator, device),
                EobTargetTempSensor(coordinator, device),
                EobProgramSensor(coordinator, device),
            ]
        )
    async_add_entities(entities)


class _EobBaseSensor(CoordinatorEntity[EobPtWifiCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: EobPtWifiCoordinator, device: EobDeviceInfo) -> None:
        super().__init__(coordinator)
        self._device = device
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


class EobCurrentTempSensor(_EobBaseSensor):
    """Current room temperature sensor."""

    _attr_translation_key = "current_temperature"
    _attr_name = "Aktuální teplota"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: EobPtWifiCoordinator, device: EobDeviceInfo) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = f"eob_pt_wifi_{device.uid_str}_current_temp"

    @property
    def native_value(self) -> float | None:
        state = self._state
        return state.status.current_temp if state and state.status else None


class EobTargetTempSensor(_EobBaseSensor):
    """Target temperature sensor."""

    _attr_translation_key = "target_temperature"
    _attr_name = "Cílová teplota"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: EobPtWifiCoordinator, device: EobDeviceInfo) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = f"eob_pt_wifi_{device.uid_str}_target_temp"

    @property
    def native_value(self) -> float | None:
        state = self._state
        return state.status.target_temp if state and state.status else None


class EobProgramSensor(_EobBaseSensor):
    """Active weekly program sensor."""

    _attr_translation_key = "active_program"
    _attr_name = "Aktivní program"
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: EobPtWifiCoordinator, device: EobDeviceInfo) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = f"eob_pt_wifi_{device.uid_str}_program"

    @property
    def native_value(self) -> str | None:
        state = self._state
        if not state or not state.status:
            return None
        pid = state.status.program_id
        return state.programs.get(pid, f"Program {pid}")
