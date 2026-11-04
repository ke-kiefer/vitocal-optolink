# Vitocal Optolink

Home Assistant integration for Viessmann heat pumps with a Vitotronic 200 type WO1C controller
(tested: Vitocal 200-A, device id `0x204C`, Vitosoft list `CU401B_A`).
It does not talk to the Optolink interface itself but to the REST API of
[pyvcontrol](../) (`/api/vcontrol/`), which is connected to the Optolink adapter.

## Entities

The entities are created from `GET /commands` (metadata) and `GET /commands/all` (values):

| API | Entity |
|---|---|
| read value with `measurement` temperature/power/pressure/percentage/duration | `sensor` with matching device class |
| `measurement: binary` (heating rod stages) | `binary_sensor` |
| 12-month counters `0x1640`/`1650`/`1660`/`1670` | `sensor`, state_class `measurement` (rolling sum, can decrease) |
| `EnergieWoche_*` | `sensor` energy/`total_increasing`, for the energy dashboard |
| `RW`, numeric, with `min_value`/`max_value` | `number` |
| everything else, including `RW` enums such as `WWeinmal` | read only |

The names match the earlier YAML REST sensors, so the entity ids stay the same
(`sensor.vitocal_200_a_aussentemperatur` etc.) as long as the device is called "Vitocal 200-A".

## Installation

Copy `custom_components/vitocal_optolink` to `/config/custom_components/`, restart Home Assistant,
then *Settings → Devices & services → Add integration → Vitocal Optolink*. Enter host, port (5000)
and base path (`/api/vcontrol/`) of the API; the token only if the API requires one.

## Development

Tests against Home Assistant 2026.10.4 in WSL (`~/ha-test/.venv`, created with
`uv venv --python 3.14` + `uv pip install pytest-homeassistant-custom-component`):

```
wsl.exe -d Ubuntu -- bash scripts/test.sh
```

To try it without a heat pump:

```
wsl.exe -d Ubuntu -- ~/ha-test/.venv/bin/python scripts/mock_api.py
wsl.exe -d Ubuntu -- bash scripts/dev_ha.sh
```

`mock_api.py` serves the real values from `tests/fixtures` and accepts writes only in memory.
`dev_ha.sh` starts a test instance at http://localhost:8123 (data in `~/ha-dev/config`); add the
integration there with host `127.0.0.1`, port `5050`.
