# Changelog

## 0.2.2
- Fixed boiler heating status detection (`0x8002` byte 6 bit `0x40` instead of byte 7 bit `0x10`).
- Fixed switching weekly programs (`preset_mode`) and returning to `AUTO` mode so they send the active scheduled temperature instead of the previous temperature (avoiding stuck `*` manual override).
- Fixed setting target temperature in `MANU` (`HEAT`) mode using mode byte `0x20` instead of `0x24`.
- Added parsing for unsolicited bare-TLV thermostat push frames (without the `0xFFFF` outer header).

## 0.2.1
- Added integration brand icon (`brand/icon.png`) for Home Assistant UI and HACS validation.

## 0.2.0
- Added weekly program schedule decoding (`0x800D`) and writing (`0x000D`).
- Added `eob_pt_wifi.set_program` Home Assistant action for updating program names and daily time/temperature slots.
- Exposed `active_program_schedule` and `all_programs` attributes on the climate entity.

## 0.1.1
- Fixed current room temperature tenths decoding (byte 2 of `0x8002` status payload).

## 0.1.0
- Initial release supporting Elektrobock BT725 WiFi (FW 20.04, `deviceType=17`) over MQTTS (`mqtt.elbock.cz:8883`).
- Added `climate`, `sensor`, `binary_sensor` platforms, UI `config_flow`, and Czech/English translations.
