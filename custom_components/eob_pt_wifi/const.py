"""Constants for the Elektrobock EOB PT-WiFi integration."""

from __future__ import annotations

DOMAIN = "eob_pt_wifi"
MANUFACTURER = "Elektrobock"

BASE_SERVER_URL = "https://data.elektrobock.cz"
API_LOGIN = "/api/Auth/login"
API_DEVICES_WITH_FCM = "/api/UsersDevices/withFcmData"

MQTT_BROKER_HOST = "mqtt.elbock.cz"
MQTT_BROKER_PORT = 8883
MQTT_KEEPALIVE = 60
MQTT_CLIENT_ID_PREFIX = "HA_PT_"

# Device types using PTWIFI MQTT topics / binary TLV protocol
DEVICE_TYPE_PT32_WIFI = 0
DEVICE_TYPE_BPT725 = 2
DEVICE_TYPE_PT14 = 14
DEVICE_TYPE_BT725_WIFI = 17
DEVICE_TYPE_PT14_WIFI_ONLY = 20

SUPPORTED_DEVICE_TYPES = {
    DEVICE_TYPE_PT32_WIFI,
    DEVICE_TYPE_BPT725,
    DEVICE_TYPE_BT725_WIFI,
}

TOPIC_PREFIX = "PTWIFI"

# Outer packet framing
FRAME_REQUEST = 0x7FFF
FRAME_RESPONSE = 0xFFFF
LENGTH_RESPONSE_FLAG = 0x4000

# TLV Item IDs (bit 15 set = read / response; bit 15 clear = write)
TLV_STATUS = 0x0002
TLV_VERSION = 0x0003
TLV_DATETIME = 0x0007
TLV_PROGRAM = 0x000D
TLV_TARGET_TEMP = 0x001B

READ_FLAG = 0x8000

# Mode constants for write 0x0002 byte[1]
WRITE_MODE_AUTO = 0x21
WRITE_MODE_MANU = 0x24
WRITE_MODE_MANU_TEMP = 0x20
WRITE_MODE_OFF = 0x20

# Status flags in 0x8002
# byte[4]: bit 0 (0x01) = AUTO (1) vs MANU (0); bit 3 (0x08) = ON/enabled
STATUS_MODE_AUTO_BIT = 0x01
STATUS_MODE_ON_BIT = 0x08

# byte[6]: bit 6 (0x40) = heating/boiler relay active
STATUS_FLAG_HEATING_BIT = 0x40

# byte[7]: bit 7 (0x80) = temp override (*) in AUTO
STATUS_FLAG_TEMP_OVERRIDE_BIT = 0x80

# Temperature limits (°C, 0.5°C steps)
TEMP_MIN = 3.0
TEMP_MAX = 39.0
TEMP_STEP = 0.5

# Weekly programs
PROGRAM_COUNT = 9

DEFAULT_SCAN_INTERVAL = 30
