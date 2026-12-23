"""Async MQTTS client for Elektrobock EOB PT-WiFi thermostats (mqtt.elbock.cz:8883)."""

from __future__ import annotations

import asyncio
import logging
import random
import ssl
import string
from typing import Callable

import paho.mqtt.client as mqtt

from .api import EobDeviceInfo
from .const import (
    MQTT_BROKER_HOST,
    MQTT_BROKER_PORT,
    MQTT_CLIENT_ID_PREFIX,
    MQTT_KEEPALIVE,
)
from .protocol import (
    DeviceState,
    WeeklyProgram,
    apply_frame_to_state,
    build_control_frame,
    build_program_write_frame,
    build_programs_read_frames,
    build_status_poll_frame,
)

_LOGGER = logging.getLogger(__name__)
_CLIENT_ID_CHARS = string.ascii_letters + string.digits


def _generate_client_id() -> str:
    suffix = "".join(random.choice(_CLIENT_ID_CHARS) for _ in range(16))
    return f"{MQTT_CLIENT_ID_PREFIX}{suffix}"


class PtWifiMqttClient:
    """Manages an MQTTS connection to a single Elektrobock PT-WiFi thermostat."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        device: EobDeviceInfo,
        on_state_update: Callable[[DeviceState], None] | None = None,
    ) -> None:
        self._loop = loop
        self._device = device
        self._on_state_update = on_state_update
        self.state = DeviceState()

        self._connected = asyncio.Event()
        self._response_event = asyncio.Event()
        self._cmd_lock = asyncio.Lock()
        self._started = False

        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=_generate_client_id(),
            protocol=mqtt.MQTTv311,
        )
        self._client.username_pw_set(device.mqtt_username, device.mqtt_pass)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.reconnect_delay_set(min_delay=2, max_delay=60)

    @property
    def is_connected(self) -> bool:
        return self._connected.is_set()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        rc = int(reason_code) if hasattr(reason_code, "__int__") else reason_code
        if rc == 0:
            client.subscribe(self._device.sub_topic, qos=0)
            self._loop.call_soon_threadsafe(self._connected.set)
            _LOGGER.info(
                "Connected to %s:%s for %s (topic %s)",
                MQTT_BROKER_HOST,
                MQTT_BROKER_PORT,
                self._device.name,
                self._device.sub_topic,
            )
        else:
            _LOGGER.error("MQTT connect failed for %s: rc=%s", self._device.name, rc)

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties=None) -> None:
        self._loop.call_soon_threadsafe(self._connected.clear)
        _LOGGER.debug("MQTT disconnected for %s (rc=%s)", self._device.name, reason_code)

    def _on_message(self, client, userdata, msg) -> None:
        data = bytes(msg.payload)
        _LOGGER.debug(
            "RX %s (%d bytes): %s",
            msg.topic,
            len(data),
            data.hex(" "),
        )
        self._loop.call_soon_threadsafe(self._handle_payload, data)

    def _handle_payload(self, data: bytes) -> None:
        updated = apply_frame_to_state(self.state, data)
        if updated:
            self._response_event.set()
            if self._on_state_update is not None:
                self._on_state_update(self.state)

    async def async_connect(self, timeout: float = 10.0) -> None:
        """Configure TLS and connect to the MQTT broker."""
        if not self._started:
            ssl_ctx = await self._loop.run_in_executor(None, ssl.create_default_context)
            self._client.tls_set_context(ssl_ctx)
            self._client.connect_async(MQTT_BROKER_HOST, MQTT_BROKER_PORT, keepalive=MQTT_KEEPALIVE)
            self._client.loop_start()
            self._started = True

        if not self._connected.is_set():
            await asyncio.wait_for(self._connected.wait(), timeout=timeout)

    async def async_disconnect(self) -> None:
        """Disconnect cleanly from the MQTT broker."""
        if self._started:
            self._started = False
            await self._loop.run_in_executor(None, self._stop_sync)
            self._connected.clear()

    def _stop_sync(self) -> None:
        try:
            self._client.disconnect()
        finally:
            self._client.loop_stop()

    async def _async_send_and_wait(self, payload: bytes, timeout: float = 5.0) -> bool:
        """Publish a frame and wait for a response frame from the thermostat."""
        if not self._connected.is_set():
            await self.async_connect(timeout=10.0)

        async with self._cmd_lock:
            self._response_event.clear()
            _LOGGER.debug("TX %s: %s", self._device.pub_topic, payload.hex(" "))
            info = self._client.publish(self._device.pub_topic, payload, qos=0)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                _LOGGER.warning("MQTT publish failed with rc=%s", info.rc)
                return False
            try:
                await asyncio.wait_for(self._response_event.wait(), timeout=timeout)
                return True
            except asyncio.TimeoutError:
                _LOGGER.debug("Timeout waiting for MQTT response from %s", self._device.name)
                return False

    async def async_poll_status(self, timeout: float = 5.0) -> bool:
        """Request current status, firmware version, target temp, and datetime."""
        return await self._async_send_and_wait(build_status_poll_frame(), timeout=timeout)

    async def async_fetch_programs(self, timeout: float = 5.0) -> None:
        """Fetch all 9 weekly program names."""
        for frame in build_programs_read_frames():
            await self._async_send_and_wait(frame, timeout=timeout)

    async def async_set_control(
        self,
        program_id: int,
        mode: str,
        target_temp: float,
        timeout: float = 5.0,
    ) -> bool:
        """Send a 0x0002 control command (program, mode, target temperature)."""
        frame = build_control_frame(program_id, mode, target_temp)
        return await self._async_send_and_wait(frame, timeout=timeout)

    async def async_write_program(
        self,
        program: WeeklyProgram,
        timeout: float = 5.0,
    ) -> bool:
        """Write a weekly heating program (0x000D) to the thermostat."""
        frame = build_program_write_frame(program)
        return await self._async_send_and_wait(frame, timeout=timeout)
