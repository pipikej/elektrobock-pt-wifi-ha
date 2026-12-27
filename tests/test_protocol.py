"""Unit tests for the BT725 WiFi binary TLV protocol using real captured packets."""

from datetime import datetime
import importlib.util
from pathlib import Path
import sys
import types

# Load protocol.py without importing homeassistant from __init__.py
PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "eob_pt_wifi"
pkg = types.ModuleType("eob_pt_wifi")
pkg.__path__ = [str(PKG_DIR)]
sys.modules["eob_pt_wifi"] = pkg

for mod_name in ("const", "protocol"):
    spec = importlib.util.spec_from_file_location(f"eob_pt_wifi.{mod_name}", PKG_DIR / f"{mod_name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"eob_pt_wifi.{mod_name}"] = mod
    spec.loader.exec_module(mod)

from eob_pt_wifi.protocol import (  # noqa: E402
    DeviceState,
    ProgramSlot,
    WeeklyProgram,
    apply_frame_to_state,
    build_control_frame,
    build_program_write_frame,
    build_programs_read_frames,
    build_status_poll_frame,
    get_scheduled_temp,
)


def test_build_status_poll_frame():
    expected = bytes.fromhex("7f ff 00 10 80 02 00 00 80 03 00 00 80 1b 00 00 80 07 00 00")
    assert build_status_poll_frame() == expected


def test_build_programs_read_frames():
    f1, f2 = build_programs_read_frames()
    assert f1 == bytes.fromhex(
        "7f ff 00 1e 80 0d 00 01 01 80 0d 00 01 02 80 0d 00 01 03 "
        "80 0d 00 01 04 80 0d 00 01 05 80 0d 00 01 06"
    )
    assert f2 == bytes.fromhex("7f ff 00 0f 80 0d 00 01 07 80 0d 00 01 08 80 0d 00 01 09")


def test_build_control_frames_match_captures():
    assert build_control_frame(1, "auto", 20.5) == bytes.fromhex("7f ff 00 07 00 02 00 03 01 21 29")
    assert build_control_frame(1, "auto", 20.0) == bytes.fromhex("7f ff 00 07 00 02 00 03 01 21 28")
    assert build_control_frame(1, "auto", 21.0) == bytes.fromhex("7f ff 00 07 00 02 00 03 01 21 2a")
    assert build_control_frame(1, "manu", 21.0) == bytes.fromhex("7f ff 00 07 00 02 00 03 01 24 2a")
    assert build_control_frame(1, "manu_temp", 22.0) == bytes.fromhex("7f ff 00 07 00 02 00 03 01 20 2c")


def test_parse_initial_status_response():
    raw = bytes.fromhex(
        "ff ff 40 26 80 02 40 0a 15 00 00 01 09 2a 00 30 00 29 "
        "80 03 40 05 20 04 11 a0 02 "
        "80 1b 40 01 2a "
        "80 07 40 06 1a 0c 17 0c 26 2d"
    )
    state = DeviceState()
    apply_frame_to_state(state, raw)

    assert state.status is not None
    assert state.status.current_temp == 21.0
    assert state.status.target_temp == 21.0
    assert state.status.program_id == 1
    assert state.status.mode == "auto"
    assert state.status.is_heating is False
    assert state.status.is_temp_override is False
    assert state.firmware == "20.04"
    assert state.device_type_from_fw == 17
    assert state.device_time == datetime(2026, 12, 23, 12, 38, 45)


def test_parse_override_and_manu_responses():
    state = DeviceState()

    # Temp lowered in AUTO -> override flag 0x80 set, relay byte 0x00 (not heating)
    raw_override = bytes.fromhex("ff ff 40 0e 80 02 40 0a 15 00 00 01 09 28 00 a0 00 29")
    apply_frame_to_state(state, raw_override)
    assert state.status.target_temp == 20.0
    assert state.status.mode == "auto"
    assert state.status.is_heating is False
    assert state.status.is_temp_override is True

    # Heating active -> byte 6 bit 0x40 set
    raw_heating = bytes.fromhex("ff ff 40 0e 80 02 40 0a 14 00 04 01 09 2a 40 20 00 29")
    apply_frame_to_state(state, raw_heating)
    assert state.status.current_temp == 20.4
    assert state.status.target_temp == 21.0
    assert state.status.mode == "auto"
    assert state.status.is_heating is True
    assert state.status.is_temp_override is False

    # Bare TLV push frame (without 0xFFFF header)
    raw_bare_idle = bytes.fromhex("80 02 40 0a 14 00 04 02 09 24 00 20 00 29")
    apply_frame_to_state(state, raw_bare_idle)
    assert state.status.program_id == 2
    assert state.status.target_temp == 18.0
    assert state.status.is_heating is False

    raw_bare_heating = bytes.fromhex("80 02 40 0a 14 00 04 01 09 2a 40 20 00 29")
    apply_frame_to_state(state, raw_bare_heating)
    assert state.status.program_id == 1
    assert state.status.target_temp == 21.0
    assert state.status.is_heating is True

    # Switched to MANU -> byte 4 = 0x08
    raw_manu = bytes.fromhex("ff ff 40 0e 80 02 40 0a 15 00 00 01 08 2a 00 20 00 29")
    apply_frame_to_state(state, raw_manu)
    assert state.status.target_temp == 21.0
    assert state.status.mode == "manu"
    assert state.status.is_heating is False
    assert state.status.is_temp_override is False

    # Fractional temperature: 14 00 08 -> 20.8 °C
    raw_frac = bytes.fromhex("ff ff 40 0e 80 02 40 0a 14 00 08 01 09 2a 00 20 00 29")
    apply_frame_to_state(state, raw_frac)
    assert state.status.current_temp == 20.8
    assert state.status.target_temp == 21.0


def test_parse_programs_response():
    raw_7_to_9 = bytes.fromhex(
        "ff ff 41 3e "
        "80 0d 40 66 07 "
        "38 2c 48 24 78 2e 90 30 b0 24 b0 24 38 2c 48 24 78 2e 90 30 b0 24 b0 24 "
        "38 2c 48 24 78 2e 90 30 b0 24 b0 24 38 2c 48 24 78 2e 90 30 b0 24 b0 24 "
        "38 2c 48 24 78 2e 90 30 b0 24 b0 24 40 2c 90 30 b0 24 b0 24 b0 24 b0 24 "
        "40 2c 90 30 b0 24 b0 24 b0 24 b0 24 00 "
        "50 72 6f 67 72 61 6d 20 30 30 37 00 20 20 20 20 "
        "80 0d 40 66 08 "
        "30 28 40 24 70 2a 88 2c b0 22 b0 22 30 28 40 24 70 2a 88 2c b0 22 b0 22 "
        "30 28 40 24 70 2a 88 2c b0 22 b0 22 30 28 40 24 70 2a 88 2c b0 22 b0 22 "
        "30 28 40 24 70 2a 88 2c b0 22 b0 22 38 2a 88 2e b0 26 b0 26 b0 26 b0 26 "
        "38 2a 88 2e b0 26 b0 26 b0 26 b0 26 00 "
        "50 72 6f 67 72 61 6d 20 30 30 38 00 20 20 20 20 "
        "80 0d 40 66 09 "
        "40 2b a8 24 a8 24 a8 24 a8 24 a8 24 40 2b a8 24 a8 24 a8 24 a8 24 a8 24 "
        "40 2b a8 24 a8 24 a8 24 a8 24 a8 24 40 2b a8 24 a8 24 a8 24 a8 24 a8 24 "
        "40 2b a8 24 a8 24 a8 24 a8 24 a8 24 40 2c a8 24 a8 24 a8 24 a8 24 a8 24 "
        "40 2c a8 24 a8 24 a8 24 a8 24 a8 24 00 "
        "48 6c 61 76 6e 69 00 00 00 00 00 00 00 00 00 00"
    )
    state = DeviceState()
    apply_frame_to_state(state, raw_7_to_9)
    assert state.programs[7] == "Program 007"
    assert state.programs[8] == "Program 008"
    assert state.programs[9] == "Hlavni"


def test_program_write_roundtrip_matches_capture():
    captured_response = bytes.fromhex(
        "ff ff 40 6a 80 0d 40 66 05 "
        "40 2a 48 24 78 2a 90 2c b8 24 b8 24 "
        "40 2a 48 24 78 2a 90 2c b8 24 b8 24 "
        "40 1a 48 24 78 3a 90 37 b8 2d b8 2d "
        "40 2a 48 24 78 2a 90 2c b8 24 b8 24 "
        "40 2a 48 24 78 2a 90 2c b8 24 b8 24 "
        "40 2a 90 2c b0 24 b0 24 b0 24 b0 24 "
        "40 2a 90 2c b0 24 b0 24 b0 24 b0 24 "
        "00 74 65 73 74 00 00 00 00 00 00 00 00 00 00 00 00"
    )
    expected_write = bytes.fromhex(
        "7f ff 00 6a 00 0d 00 66 05 "
        "40 2a 48 24 78 2a 90 2c b8 24 b8 24 "
        "40 2a 48 24 78 2a 90 2c b8 24 b8 24 "
        "40 1a 48 24 78 3a 90 37 b8 2d b8 2d "
        "40 2a 48 24 78 2a 90 2c b8 24 b8 24 "
        "40 2a 48 24 78 2a 90 2c b8 24 b8 24 "
        "40 2a 90 2c b0 24 b0 24 b0 24 b0 24 "
        "40 2a 90 2c b0 24 b0 24 b0 24 b0 24 "
        "00 74 65 73 74 00 00 00 00 00 00 00 00 00 00 00 00"
    )

    state = DeviceState()
    apply_frame_to_state(state, captured_response)
    prog = state.program_schedules[5]
    assert prog.name == "test"
    assert prog.days["wed"][0] == ProgramSlot("08:00", 13.0)
    assert prog.days["wed"][2] == ProgramSlot("15:00", 29.0)
    assert prog.days["wed"][3] == ProgramSlot("18:00", 27.5)
    assert prog.days["wed"][4] == ProgramSlot("23:00", 22.5)

    # Exact byte-for-byte round-trip match against captured TX frame!
    assert build_program_write_frame(prog) == expected_write

    # Also test automatic padding when fewer than 6 slots are passed
    short_prog = WeeklyProgram(
        program_id=5,
        name="test",
        days={
            **prog.days,
            "sat": [ProgramSlot("08:00", 21.0), ProgramSlot("18:00", 22.0), ProgramSlot("22:00", 18.0)],
            "sun": [ProgramSlot("08:00", 21.0), ProgramSlot("18:00", 22.0), ProgramSlot("22:00", 18.0)],
        },
    )
    assert build_program_write_frame(short_prog) == expected_write


def test_get_scheduled_temp():
    prog = WeeklyProgram(
        program_id=1,
        name="P1",
        days={
            "mon": [ProgramSlot("06:00", 21.0), ProgramSlot("22:00", 18.0)],
            "tue": [ProgramSlot("06:00", 21.5), ProgramSlot("22:00", 18.5)],
            "wed": [ProgramSlot("06:00", 21.0), ProgramSlot("22:00", 18.0)],
            "thu": [ProgramSlot("06:00", 21.0), ProgramSlot("22:00", 18.0)],
            "fri": [ProgramSlot("06:00", 21.0), ProgramSlot("22:00", 18.0)],
            "sat": [ProgramSlot("08:00", 22.0), ProgramSlot("23:00", 19.0)],
            "sun": [ProgramSlot("08:00", 22.0), ProgramSlot("22:00", 17.5)],
        },
    )
    # Monday 10:00 -> 21.0
    assert get_scheduled_temp(prog, datetime(2026, 12, 28, 10, 0)) == 21.0
    # Monday 05:30 (before first slot) -> carries over Sunday's last slot (17.5)
    assert get_scheduled_temp(prog, datetime(2026, 12, 28, 5, 30)) == 17.5
    # Tuesday 22:00 (exact boundary) -> 18.5
    assert get_scheduled_temp(prog, datetime(2026, 12, 29, 22, 0)) == 18.5


if __name__ == "__main__":
    test_build_status_poll_frame()
    test_build_programs_read_frames()
    test_build_control_frames_match_captures()
    test_parse_initial_status_response()
    test_parse_override_and_manu_responses()
    test_parse_programs_response()
    test_program_write_roundtrip_matches_capture()
    test_get_scheduled_temp()
    print("All protocol tests passed!")
