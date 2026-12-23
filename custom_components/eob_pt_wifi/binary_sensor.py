"""Binary sensor platform for Elektrobock EOB PT-WiFi."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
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
    """Set up EOB PT-WiFi binary sensors."""
    coordinator: EobPtWifiCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = []
    for device in coordinator.devices.values():
        entities.extend(
            [
                EobHeatingBinarySensor(coordinator, device),
                EobTempOverrideBinarySensor(coordinator, device),
            ]
        )
    async_add_entities(entities)


class _EobBaseBinarySensor(CoordinatorEntity[EobPtWifiCoordinator], BinarySensorEntity):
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


class EobHeatingBinarySensor(_EobBaseBinarySensor):
    """Indicates whether the boiler relay is currently heating."""

    _attr_name = "Topení (kotel)"
    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, coordinator: EobPtWifiCoordinator, device: EobDeviceInfo) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = f"eob_pt_wifi_{device.uid_str}_heating"

    @property
    def is_on(self) -> bool | None:
        state = self._state
        return state.status.is_heating if state and state.status else None


class EobTempOverrideBinarySensor(_EobBaseBinarySensor):
    """Indicates temporary manual temperature override in AUTO mode."""

    _attr_name = "Dočasná změna teploty"
    _attr_icon = "mdi:thermometer-alert"

    def __init__(self, coordinator: EobPtWifiCoordinator, device: EobDeviceInfo) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = f"eob_pt_wifi_{device.uid_str}_override"

    @property
    def is_on(self) -> bool | None:
        state = self._state
        return state.status.is_temp_override if state and state.status else None
