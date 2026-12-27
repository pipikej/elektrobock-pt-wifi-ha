"""Binary TLV protocol encoder/decoder for Elektrobock EOB PT-WiFi (BT725 WiFi)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .const import (
    FRAME_REQUEST,
    FRAME_RESPONSE,
    LENGTH_RESPONSE_FLAG,
    READ_FLAG,
    STATUS_FLAG_HEATING_BIT,
    STATUS_FLAG_TEMP_OVERRIDE_BIT,
    STATUS_MODE_AUTO_BIT,
    STATUS_MODE_ON_BIT,
    TEMP_MAX,
    TEMP_MIN,
    TLV_DATETIME,
    TLV_PROGRAM,
    TLV_STATUS,
    TLV_TARGET_TEMP,
    TLV_VERSION,
    WRITE_MODE_AUTO,
    WRITE_MODE_MANU,
    WRITE_MODE_MANU_TEMP,
    WRITE_MODE_OFF,
)


@dataclass
class ThermostatStatus:
    """Decoded 0x8002 status payload from BT725 WiFi."""

    current_temp: float
    target_temp: float
    program_id: int
    mode: str  # "auto", "manu", "off"
    is_heating: bool
    is_temp_override: bool
    raw_mode_byte: int
    raw_flags_byte: int
    aux_temp: float | None = None
    raw_hex: str = ""


@dataclass
class ProgramSlot:
    """Single time/temperature transition in a daily schedule."""

    time: str  # "HH:MM" (10-minute resolution)
    temp: float  # °C (0.5°C resolution)

    def to_dict(self) -> dict[str, Any]:
        return {"time": self.time, "temp": self.temp}


DAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SLOTS_PER_DAY = 6


@dataclass
class WeeklyProgram:
    """Full 7-day weekly heating program (0x800D / 0x000D)."""

    program_id: int
    name: str
    days: dict[str, list[ProgramSlot]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "program_id": self.program_id,
            "name": self.name,
            "days": {
                day: [slot.to_dict() for slot in self.days.get(day, [])]
                for day in DAY_KEYS
            },
        }


@dataclass
class DeviceState:
    """Aggregated state parsed from MQTT responses."""

    status: ThermostatStatus | None = None
    firmware: str | None = None
    device_type_from_fw: int | None = None
    device_time: datetime | None = None
    programs: dict[int, str] = field(default_factory=dict)
    program_schedules: dict[int, WeeklyProgram] = field(default_factory=dict)
    raw_items: dict[int, bytes] = field(default_factory=dict)


def encode_temp(temp: float) -> int:
    """Encode °C temperature to half-degree byte (e.g. 21.0 -> 0x2a)."""
    clamped = max(TEMP_MIN, min(TEMP_MAX, temp))
    return int(round(clamped * 2))


def decode_temp(raw_byte: int) -> float:
    """Decode half-degree byte to °C (e.g. 0x2a -> 21.0)."""
    return raw_byte / 2.0


def encode_time_byte(time_str: str) -> int:
    """Encode 'HH:MM' into BT725 time byte: (hour << 3) | (minute // 10)."""
    parts = time_str.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format '{time_str}', expected 'HH:MM'")
    hour = int(parts[0])
    minute = int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Time out of range: '{time_str}'")
    ten_min = min(5, minute // 10)
    return (hour << 3) | ten_min


def decode_time_byte(raw_byte: int) -> str:
    """Decode BT725 time byte into 'HH:MM'."""
    hour = (raw_byte >> 3) & 0x1F
    minute = (raw_byte & 0x07) * 10
    return f"{hour:02d}:{minute:02d}"


def build_tlv(item_id: int, payload: bytes = b"") -> bytes:
    """Build a single TLV item."""
    return item_id.to_bytes(2, "big") + len(payload).to_bytes(2, "big") + payload


def build_frame(tlvs: list[bytes]) -> bytes:
    """Wrap one or more TLV items in a 0x7FFF request frame."""
    body = b"".join(tlvs)
    return FRAME_REQUEST.to_bytes(2, "big") + len(body).to_bytes(2, "big") + body


def build_status_poll_frame() -> bytes:
    """Build standard status poll frame (status, version, target temp, datetime)."""
    return build_frame(
        [
            build_tlv(READ_FLAG | TLV_STATUS),
            build_tlv(READ_FLAG | TLV_VERSION),
            build_tlv(READ_FLAG | TLV_TARGET_TEMP),
            build_tlv(READ_FLAG | TLV_DATETIME),
        ]
    )


def build_programs_read_frames() -> list[bytes]:
    """Build frames to read all 9 weekly programs (split 1..6 and 7..9 like the app)."""
    frame1 = build_frame([build_tlv(READ_FLAG | TLV_PROGRAM, bytes([i])) for i in range(1, 7)])
    frame2 = build_frame([build_tlv(READ_FLAG | TLV_PROGRAM, bytes([i])) for i in range(7, 10)])
    return [frame1, frame2]


def build_control_frame(program_id: int, mode: str, target_temp: float) -> bytes:
    """Build a 0x0002 control write frame.

    Args:
        program_id: Program number 1..9.
        mode: "auto", "manu", "manu_temp", or "off".
        target_temp: Target temperature in °C (0.5°C steps).
    """
    prog = max(1, min(9, int(program_id)))
    if mode == "auto":
        mode_byte = WRITE_MODE_AUTO
    elif mode == "manu":
        mode_byte = WRITE_MODE_MANU
    elif mode == "manu_temp":
        mode_byte = WRITE_MODE_MANU_TEMP
    elif mode == "off":
        mode_byte = WRITE_MODE_OFF
    else:
        raise ValueError(f"Unsupported mode: {mode}")

    temp_byte = encode_temp(target_temp)
    return build_frame([build_tlv(TLV_STATUS, bytes([prog, mode_byte, temp_byte]))])


def get_scheduled_temp(program: WeeklyProgram, now: datetime) -> float | None:
    """Return the active scheduled target temperature for `program` at `now`."""
    day_idx = now.weekday()  # 0=mon .. 6=sun
    now_mins = now.hour * 60 + now.minute

    def _slot_mins(slot: ProgramSlot) -> int:
        h, m = slot.time.split(":")
        return int(h) * 60 + int(m)

    today_slots = program.days.get(DAY_KEYS[day_idx], [])
    best_temp: float | None = None
    best_mins = -1
    for slot in today_slots:
        sm = _slot_mins(slot)
        if sm <= now_mins and sm >= best_mins:
            best_mins = sm
            best_temp = slot.temp

    if best_temp is not None:
        return best_temp

    # Before the first slot of today: carry over the last slot of yesterday.
    prev_slots = program.days.get(DAY_KEYS[(day_idx - 1) % 7], [])
    if prev_slots:
        return max(prev_slots, key=_slot_mins).temp

    return None


def build_program_write_frame(program: WeeklyProgram) -> bytes:
    """Build a 110-byte 0x000D weekly program write frame."""
    prog_id = max(1, min(9, int(program.program_id)))
    payload = bytearray()
    payload.append(prog_id)

    for day in DAY_KEYS:
        slots = list(program.days.get(day, []))
        if not slots:
            slots = [ProgramSlot("00:00", 18.0)]
        # Pad to 6 slots by repeating the last slot (matches official app behavior)
        while len(slots) < SLOTS_PER_DAY:
            slots.append(slots[-1])
        for slot in slots[:SLOTS_PER_DAY]:
            payload.append(encode_time_byte(slot.time))
            payload.append(encode_temp(slot.temp))

    payload.append(0x00)

    # 16-byte null-padded name (latin-1/ASCII)
    encoded_name = program.name.encode("latin-1", errors="ignore")[:16]
    payload.extend(encoded_name.ljust(16, b"\x00"))

    return build_frame([build_tlv(TLV_PROGRAM, bytes(payload))])


def parse_frame(data: bytes) -> dict[int, bytes]:
    """Parse an incoming 0xFFFF response frame or bare TLV push frame into {tlv_id: payload}."""
    if len(data) < 4:
        return {}

    frame_type = int.from_bytes(data[0:2], "big")
    if frame_type == FRAME_RESPONSE:
        raw_len = int.from_bytes(data[2:4], "big")
        body_len = raw_len & ~LENGTH_RESPONSE_FLAG
        body = data[4 : 4 + body_len]
    elif frame_type & READ_FLAG:
        # Unsolicited thermostat push frames arrive as bare TLVs without the 0xFFFF header
        body = data
    else:
        return {}

    items: dict[int, bytes] = {}
    offset = 0
    while offset + 4 <= len(body):
        item_id = int.from_bytes(body[offset : offset + 2], "big")
        item_raw_len = int.from_bytes(body[offset + 2 : offset + 4], "big")
        item_len = item_raw_len & ~LENGTH_RESPONSE_FLAG
        offset += 4
        if offset + item_len > len(body):
            break
        payload = body[offset : offset + item_len]
        offset += item_len
        # For repeated IDs like 0x800d (programs), store all under a list or handle separately
        if item_id == (READ_FLAG | TLV_PROGRAM):
            items.setdefault(item_id, b"")
            items[item_id] += len(payload).to_bytes(2, "big") + payload
        else:
            items[item_id] = payload
    return items


def decode_status(payload: bytes) -> ThermostatStatus | None:
    """Decode 10-byte 0x8002 status payload."""
    if len(payload) < 8:
        return None

    # Bytes 0..1 = integer °C (little-endian signed), Byte 2 = tenths (0..9)
    # Example: 14 00 08 -> 20.8 °C; 15 00 00 -> 21.0 °C
    whole_temp = int.from_bytes(payload[0:2], "little", signed=True)
    tenths = payload[2]
    current_temp = round(whole_temp + (tenths / 10.0) * (-1 if whole_temp < 0 else 1), 1)
    program_id = payload[3]
    mode_byte = payload[4]
    target_temp = decode_temp(payload[5])
    relay_byte = payload[6]
    flags_byte = payload[7]
    aux_temp = decode_temp(payload[9]) if len(payload) >= 10 else None

    if not (mode_byte & STATUS_MODE_ON_BIT):
        mode = "off"
    elif mode_byte & STATUS_MODE_AUTO_BIT:
        mode = "auto"
    else:
        mode = "manu"

    is_heating = bool(relay_byte & STATUS_FLAG_HEATING_BIT)
    is_temp_override = bool(flags_byte & STATUS_FLAG_TEMP_OVERRIDE_BIT)

    return ThermostatStatus(
        current_temp=current_temp,
        target_temp=target_temp,
        program_id=program_id,
        mode=mode,
        is_heating=is_heating,
        is_temp_override=is_temp_override,
        raw_mode_byte=mode_byte,
        raw_flags_byte=flags_byte,
        aux_temp=aux_temp,
        raw_hex=payload.hex(" "),
    )


def decode_version(payload: bytes) -> tuple[str | None, int | None]:
    """Decode 0x8003 version payload (e.g. 20 04 11 a0 02 -> ('20.04', 17))."""
    if len(payload) < 3:
        return None, None
    fw_str = f"{payload[0]:02x}.{payload[1]:02x}"
    dev_type = payload[2]
    return fw_str, dev_type


def decode_datetime(payload: bytes) -> datetime | None:
    """Decode 6-byte 0x8007 datetime payload (YY MM DD HH MM SS)."""
    if len(payload) < 6:
        return None
    try:
        return datetime(
            2000 + payload[0],
            payload[1],
            payload[2],
            payload[3],
            payload[4],
            payload[5],
        )
    except ValueError:
        return None


def decode_programs(packed_payload: bytes) -> dict[int, WeeklyProgram]:
    """Decode one or more 0x800D program payloads into {program_id: WeeklyProgram}."""
    programs: dict[int, WeeklyProgram] = {}
    offset = 0
    while offset + 2 <= len(packed_payload):
        plen = int.from_bytes(packed_payload[offset : offset + 2], "big")
        offset += 2
        if offset + plen > len(packed_payload):
            break
        chunk = packed_payload[offset : offset + plen]
        offset += plen
        if len(chunk) >= 102:
            prog_id = chunk[0]
            days: dict[str, list[ProgramSlot]] = {}
            pos = 1
            for day in DAY_KEYS:
                day_slots: list[ProgramSlot] = []
                for _ in range(SLOTS_PER_DAY):
                    t_str = decode_time_byte(chunk[pos])
                    temp_val = decode_temp(chunk[pos + 1])
                    day_slots.append(ProgramSlot(time=t_str, temp=temp_val))
                    pos += 2
                days[day] = day_slots
            raw_name = chunk[86:102].split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()
            programs[prog_id] = WeeklyProgram(
                program_id=prog_id,
                name=raw_name or f"Program {prog_id}",
                days=days,
            )
    return programs


def apply_frame_to_state(state: DeviceState, data: bytes) -> dict[str, Any]:
    """Parse an incoming MQTT frame and update DeviceState in place."""
    items = parse_frame(data)
    updated: dict[str, Any] = {}

    for item_id, payload in items.items():
        state.raw_items[item_id] = payload

        if item_id == (READ_FLAG | TLV_STATUS):
            status = decode_status(payload)
            if status:
                state.status = status
                updated["status"] = status
        elif item_id == (READ_FLAG | TLV_VERSION):
            fw, dtype = decode_version(payload)
            if fw:
                state.firmware = fw
                state.device_type_from_fw = dtype
                updated["firmware"] = fw
        elif item_id == (READ_FLAG | TLV_DATETIME):
            dt = decode_datetime(payload)
            if dt:
                state.device_time = dt
                updated["device_time"] = dt
        elif item_id == (READ_FLAG | TLV_PROGRAM):
            progs = decode_programs(payload)
            if progs:
                for pid, prog in progs.items():
                    state.programs[pid] = prog.name
                    state.program_schedules[pid] = prog
                updated["programs"] = progs

    return updated
