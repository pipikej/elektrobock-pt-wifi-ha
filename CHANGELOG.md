# Changelog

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
