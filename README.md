# Vitocal Optolink

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![Validate](https://github.com/ke-kiefer/vitocal-optolink/actions/workflows/validate.yml/badge.svg)](https://github.com/ke-kiefer/vitocal-optolink/actions/workflows/validate.yml)
[![Tests](https://github.com/ke-kiefer/vitocal-optolink/actions/workflows/tests.yml/badge.svg)](https://github.com/ke-kiefer/vitocal-optolink/actions/workflows/tests.yml)

Home Assistant integration and Optolink REST API for Viessmann heat pumps with a Vitotronic 200
type WO1C controller (tested: Vitocal 200-A, device id `0x204C`, Vitosoft list `CU401B_A`).

The repository contains two parts that are versioned together:

| Folder | Content | Runs on |
|---|---|---|
| `custom_components/vitocal_optolink/` | Home Assistant integration (this is what HACS installs) | Home Assistant |
| `api/` | pyvcontrol with a REST API (`/api/vcontrol/`), talks to the heat pump through the Optolink adapter | computer at the Optolink adapter, e.g. a Raspberry Pi |

The integration does not talk to the Optolink interface itself, only to the API. It needs the
`GET /info` endpoint, which older pyvcontrol versions do not have. For setting up the API see
[api/README.md](api/README.md).

## Origin

The Optolink part in `api/` is based on [pyvcontrol](https://github.com/joppi588/pyvcontrol) by
Jochen Schmähling. Without his project this one would not exist. Thank you! Communication,
telegrams and data types essentially come from there. Additions include the REST API, the command
list as JSON, writing with read-back, more data types and the weekly energy balance.

## Installation with HACS

1. HACS → menu at the top right (⋮) → **Custom repositories**
2. Add the repository `https://github.com/ke-kiefer/vitocal-optolink` with type **Integration**
3. Search for **Vitocal Optolink** in HACS and download it
4. Restart Home Assistant
5. *Settings → Devices & services → Add integration → Vitocal Optolink*

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ke-kiefer&repository=vitocal-optolink&category=integration)

Requires Home Assistant 2026.10 or newer.

### Manual

Copy `custom_components/vitocal_optolink` to `/config/custom_components/` and restart Home
Assistant.

## Setup

| Field | Meaning |
|---|---|
| Name | Device name, the entity ids are derived from it (default "Vitocal 200-A") |
| Host, port | Address of the pyvcontrol API, port usually `5000` |
| Base path | usually `/api/vcontrol/` |
| API token | only if the API requires one |

Options (*Configure* on the integration):

- **Interval:** seconds between two reads of all values, default 60. One read takes about 7 seconds
  on the device.
- **Write delay:** seconds to wait for further changes after a setpoint was changed, default 3.
  When clicking through values with the arrows, only the last one is written. This spares the
  EEPROM of the controller.

## Entities

The entities are created from `GET /commands` (metadata) and `GET /commands/all` (values):

| API | Entity |
|---|---|
| read value with `measurement` temperature/power/pressure/percentage/duration | `sensor` with matching device class |
| `measurement: binary` (heating rod stages, valves) | `binary_sensor` |
| 12-month counters `0x1640`/`1650`/`1660`/`1670` | `sensor`, state_class `measurement` (rolling sum, can decrease) |
| `EnergieWoche_*` | `sensor` energy/`total_increasing`, for the energy dashboard |
| `RW`, numeric, with `min_value`/`max_value` | `number` |
| everything else, including `RW` enums such as `WWeinmal` | read only |

The entity names are German and match the earlier YAML REST sensors, so the entity ids stay the
same (`sensor.vitocal_200_a_aussentemperatur` etc.) as long as the device is called
"Vitocal 200-A". Remove the old YAML sensors and restart Home Assistant before switching,
otherwise the new entities get the suffix `_2`.

## Development

The tests use `pytest-homeassistant-custom-component` (Home Assistant 2026.10.4, Python 3.14) and
run on GitHub on every push. Locally, e.g. in WSL:

```
uv venv --python 3.14 ~/ha-test/.venv
uv pip install --python ~/ha-test/.venv pytest-homeassistant-custom-component==0.13.375
bash scripts/test.sh
```

To try it without a heat pump:

```
~/ha-test/.venv/bin/python scripts/mock_api.py
bash scripts/dev_ha.sh
```

`mock_api.py` serves real values from `tests/fixtures` and accepts writes only in memory.
`dev_ha.sh` starts a test instance at http://localhost:8123 (data in `~/ha-dev/config`). Add the
integration there with host `127.0.0.1`, port `5050`.

The icon in `custom_components/vitocal_optolink/brand/` is drawn by `scripts/make_icon.py`.

Tests of the API (in `api/`, without a heat pump):

```
cd api
pip install pyserial deprecated flask
python -m unittest tests.testViData tests.testWO1C tests.testWriteAPI
```

## Releasing

API and integration share one version.

1. Increase `version` in `custom_components/vitocal_optolink/manifest.json`
2. Commit, tag `vX.Y.Z`, create a GitHub **release** for this tag

HACS offers the releases as versions. A tag alone is not enough.

## License

GPL-3.0-or-later, see [LICENSE](LICENSE). This applies to the whole repository, as for pyvcontrol.
