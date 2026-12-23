"""Async REST API client for Elektrobock (data.elektrobock.cz)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import aiohttp

from .const import API_DEVICES_WITH_FCM, API_LOGIN, BASE_SERVER_URL, SUPPORTED_DEVICE_TYPES


class EobApiError(Exception):
    """Generic Elektrobock API error."""


class EobAuthError(EobApiError):
    """Authentication failed."""


@dataclass
class EobDeviceInfo:
    """Device metadata returned by the Elektrobock cloud API."""

    device_id: int
    unique_identifier: int
    device_type: int
    name: str
    firmware: str
    mqtt_pass: str
    raw: dict[str, Any]

    @property
    def uid_str(self) -> str:
        return f"{self.unique_identifier:06d}"

    @property
    def mqtt_username(self) -> str:
        return f"PTWIFI_{self.uid_str}"

    @property
    def pub_topic(self) -> str:
        return f"PTWIFI/I/{self.uid_str}"

    @property
    def sub_topic(self) -> str:
        return f"PTWIFI/O/{self.uid_str}"


class EobApiClient:
    """Client for Elektrobock cloud authentication and device discovery."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._auth_token: str | None = None
        self._user_id: int | None = None

    async def async_login(self) -> None:
        """Authenticate against data.elektrobock.cz and store bearer token."""
        url = f"{BASE_SERVER_URL}{API_LOGIN}"
        try:
            async with self._session.post(
                url,
                json={"userName": self._username, "password": self._password},
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status in (401, 403):
                    raise EobAuthError("Invalid username or password")
                if resp.status != 200:
                    raise EobApiError(f"Login failed with HTTP {resp.status}")
                data = await resp.json()
        except aiohttp.ClientError as err:
            raise EobApiError(f"Cannot connect to Elektrobock API: {err}") from err

        token = data.get("authToken")
        user_id = data.get("id")
        if not token or not user_id:
            raise EobAuthError("Login response missing authToken or user id")

        self._auth_token = token
        self._user_id = int(user_id)

    async def async_get_devices(self, only_supported: bool = True) -> list[EobDeviceInfo]:
        """Fetch devices associated with the account."""
        if not self._auth_token or not self._user_id:
            await self.async_login()

        raw_list = await self._fetch_devices_raw()
        devices: list[EobDeviceInfo] = []
        for item in raw_list:
            dtype = item.get("deviceType")
            uid = item.get("uniqueIdentifier")
            mqtt_pass = item.get("mqttPass")
            if uid is None or not mqtt_pass:
                continue
            if only_supported and dtype not in SUPPORTED_DEVICE_TYPES:
                continue
            devices.append(
                EobDeviceInfo(
                    device_id=int(item["deviceId"]),
                    unique_identifier=int(uid),
                    device_type=int(dtype),
                    name=item.get("name") or f"BT725 ({int(uid):06d})",
                    firmware=item.get("firmwareVersionStringFromDevice") or "unknown",
                    mqtt_pass=str(mqtt_pass),
                    raw=item,
                )
            )
        return devices

    async def _fetch_devices_raw(self) -> list[dict[str, Any]]:
        url = f"{BASE_SERVER_URL}{API_DEVICES_WITH_FCM}"
        headers = {"Authorization": f"Bearer {self._auth_token}"}
        params = {"userId": str(self._user_id)}

        try:
            async with self._session.get(
                url,
                headers=headers,
                params=params,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status == 401:
                    await self.async_login()
                    headers = {"Authorization": f"Bearer {self._auth_token}"}
                    async with self._session.get(
                        url,
                        headers=headers,
                        params=params,
                        timeout=aiohttp.ClientTimeout(total=15),
                    ) as retry_resp:
                        if retry_resp.status != 200:
                            raise EobApiError(f"Failed to fetch devices: HTTP {retry_resp.status}")
                        return await retry_resp.json() or []
                if resp.status != 200:
                    raise EobApiError(f"Failed to fetch devices: HTTP {resp.status}")
                return await resp.json() or []
        except aiohttp.ClientError as err:
            raise EobApiError(f"Network error while fetching devices: {err}") from err
