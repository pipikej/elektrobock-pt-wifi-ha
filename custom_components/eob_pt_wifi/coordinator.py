"""DataUpdateCoordinator for Elektrobock EOB PT-WiFi."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EobApiClient, EobApiError, EobDeviceInfo
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .mqtt_client import PtWifiMqttClient
from .protocol import DAY_KEYS, DeviceState, ProgramSlot, WeeklyProgram

_LOGGER = logging.getLogger(__name__)


class EobPtWifiCoordinator(DataUpdateCoordinator[dict[int, DeviceState]]):
    """Coordinates REST discovery and MQTTS state updates for PT-WiFi thermostats."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.entry = entry
        session = async_get_clientsession(hass)
        self.api = EobApiClient(
            session=session,
            username=entry.data[CONF_USERNAME],
            password=entry.data[CONF_PASSWORD],
        )
        self.devices: dict[int, EobDeviceInfo] = {}
        self.clients: dict[int, PtWifiMqttClient] = {}

    async def _async_update_data(self) -> dict[int, DeviceState]:
        """Discover devices on first run and poll MQTT status."""
        try:
            if not self.devices:
                discovered = await self.api.async_get_devices(only_supported=True)
                for dev in discovered:
                    self.devices[dev.device_id] = dev
                    client = PtWifiMqttClient(
                        loop=self.hass.loop,
                        device=dev,
                        on_state_update=lambda _state, did=dev.device_id: self._on_mqtt_push(did),
                    )
                    self.clients[dev.device_id] = client
                    await client.async_connect(timeout=10.0)
                    await client.async_fetch_programs(timeout=5.0)
        except EobApiError as err:
            raise UpdateFailed(f"Elektrobock API error: {err}") from err
        except Exception as err:
            raise UpdateFailed(f"Error connecting to Elektrobock MQTT: {err}") from err

        for dev_id, client in self.clients.items():
            try:
                await client.async_poll_status(timeout=5.0)
            except Exception as err:
                _LOGGER.warning("Failed polling device %s: %s", dev_id, err)

        return {dev_id: client.state for dev_id, client in self.clients.items()}

    def _on_mqtt_push(self, device_id: int) -> None:
        """Notify HA entities immediately when an MQTT message arrives."""
        self.async_set_updated_data(
            {dev_id: client.state for dev_id, client in self.clients.items()}
        )

    async def async_set_control(
        self,
        device_id: int,
        program_id: int,
        mode: str,
        target_temp: float,
    ) -> None:
        """Send control command and update HA state."""
        client = self.clients[device_id]
        await client.async_set_control(program_id, mode, target_temp, timeout=5.0)
        self.async_set_updated_data(
            {dev_id: c.state for dev_id, c in self.clients.items()}
        )

    async def async_set_program(
        self,
        device_id: int,
        program_id: int,
        name: str | None = None,
        day_updates: dict[str, list[dict]] | None = None,
    ) -> None:
        """Merge updates into an existing weekly program and write it via MQTT."""
        client = self.clients[device_id]
        existing = client.state.program_schedules.get(program_id)

        if existing is not None:
            merged_days = {
                day: list(existing.days.get(day, []))
                for day in DAY_KEYS
            }
            merged_name = name if name is not None else existing.name
        else:
            merged_days = {day: [ProgramSlot("00:00", 18.0)] for day in DAY_KEYS}
            merged_name = name if name is not None else f"Program {program_id:03d}"

        if day_updates:
            for day, raw_slots in day_updates.items():
                if day in DAY_KEYS and raw_slots:
                    merged_days[day] = [
                        ProgramSlot(time=str(s["time"]), temp=float(s["temp"]))
                        for s in raw_slots
                    ]

        updated_prog = WeeklyProgram(
            program_id=program_id,
            name=merged_name,
            days=merged_days,
        )
        await client.async_write_program(updated_prog, timeout=5.0)
        self.async_set_updated_data(
            {dev_id: c.state for dev_id, c in self.clients.items()}
        )

    async def async_shutdown(self) -> None:
        """Disconnect all MQTTS clients."""
        for client in self.clients.values():
            await client.async_disconnect()
        self.clients.clear()
