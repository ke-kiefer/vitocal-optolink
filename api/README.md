# Communication with Viessmann heating via Optolink interface


![Python Logo](https://www.python.org/static/community_logos/python-logo.png "Sample inline image")

Python package to communicate with Viessmann heatings via the optolink serial interface.
Replacement for vcontrold when using a python environment.

## Origin and changes

This version is a further development of [pyvcontrol][pyvcontrol] by Jochen Schmähling
(GPL-3.0-or-later, state of 2021/2022). `viControl.py`, `viData.py`, `viTelegram.py`, `viTools.py`
and the older tests essentially come from there. Changed or new compared to the original:

- REST API with Flask (`viAPI.py`), reading and writing, `GET /info` with the device id
- command list as JSON (`config/viCommands.json`) instead of in the code, settings in `config/viConfig.json`
- writing with limits, comparison before and read-back after writing
- more data types (values with status byte `IS10S`/`IUNONS`, device id `DI`)
- weekly energy balance via the function call `0xB800`
- lock for the interface with a timeout, response 503 "busy" instead of hanging

## Setup

1. Create a Python environment: `python3 -m venv .venv && .venv/bin/pip install pyserial deprecated flask`
2. Copy `config/viConfig.example.json` to `config/viConfig.json` and adjust it:
   `optolink_device` (preferably the path under `/dev/serial/by-id/`), `api_write_enabled`.
   `viConfig.json` is not in the repository, so a `git pull` does not overwrite it.
3. Start: `.venv/bin/python -m pyvcontrol.viAPI` (in the `api/` folder), the API is then at
   `http://<host>:5000/api/vcontrol/`.

The API has no authentication yet. With `api_write_enabled: true`, anyone who can reach it on the
network can write setpoints.

## Original description

New development based on
-  [SmartHomeNG plugin (Python)][SHNGpyPlugin]
-  [vcontrold][vcontrold]

Motivation:
- Python module to access the Viessmann heating directly (without going through vcontrold)

Limitations/known issues:
 - only V200WO1C/P300 implemented.

Example code:
- testViessmann.py: reads all defined commands.

Writing values through the REST API:
- `PUT /api/vcontrol/command/<name>` with a JSON body, e.g.
  `curl -X PUT -H "Content-Type: application/json" -d '{"value": 45.0}' http://<pi>:5000/api/vcontrol/command/SolltempWarmwasser`
- Only commands with `"access_mode": "RW"`. Numeric values only if `min_value` and `max_value` are set in
  `viCommands.json`; values outside are rejected (HTTP 400) before anything is sent to the heating.
  Choice values (data types `BA`, `OO`) are checked against the known options.
- Configured as writable: `SolltempWarmwasser` (10–60 °C), `RaumtempSollHK1` (10–30 °C),
  `HKLNiveau` (−15…40), `HKLNeigung` (0.0–3.5), `WWeinmal`.
- Can be switched off with `"api_write_enabled": false` in `viConfig.json`. The API has no
  authentication and listens on all interfaces (`api_host`) - anyone on the network can write then.
- The current value is read before writing. Only if it differs, a write command is sent to the
  heating, followed by a read-back. Response: `"changed": false` if the heating already had the value;
  HTTP 502 if the value read back differs from the requested one. The encoded bytes are compared, so
  e.g. 21.04 and 21.0 count as equal (the heating stores tenths).
- Every write is logged with level INFO.

Notes on the Vitotronic 200 WO1C (Vitocal 200-A, device id `0x204C`):
- The energy counters `0x1640`/`0x1650`/`0x1660`/`0x1670` are in 0.1 kWh (data type `IU10`) if the
  energy balance factor `0x163F` = 1 (factory setting). They are rolling 12-month sums that can also
  decrease.
- Weekly energy balance via the function call `0xB800`: `viControl().read_energy_balance(weekday)` or
  REST `GET /api/vcontrol/energy[/<weekday>]`. Values are cumulated from Monday up to and including
  `weekday` (0 = Monday … 6 = Sunday = weekly total); `week`/`year` in the result show the week.
- Records with a status byte (`SensorTempMitStatus` 0x01C0–0x01F9, `DkkTempMitStatus`/`DkkDrueckeMitStatus`
  0xB400–0xB4FF) are read with their full length (3 bytes) and data type `IS10S`. Invalid sensors return `None`.
- `0x16A4` (electrical power) must be read with 4 bytes; the WO1C rejects a 2-byte request.
  `0x16A5`, `0x16A0`, `0x16A1` (power values according to the openv community) are defined in
  `viCommands.json` but disabled until address and length are verified at the device.
- `/commands/all` continues reading after a rejected command and reports it there as `{"error": ...}`.
- Energy of the current calendar week (Monday 00:00 until now) in `/commands/all` and at
  `GET /api/vcontrol/energy/week`: `EnergieWoche_{Heizen,WW,Gesamt}_{Waerme,Strom}` in kWh
  (`state_class: total_increasing`, drop to 0 on Mondays) and `ArbeitszahlWoche_{Heizen,WW,Gesamt}`
  (`null` as long as no electricity was used). If the heating still returns the previous week (clock
  not yet switched shortly after midnight on Monday), 0 is reported. Use these values for the Home
  Assistant energy dashboard, not the 12-month counters (they can decrease).
- The operating mode `0xB000` is configured read only because the heat pump is controlled by a relay
  ("external override"). The data type knows `OFF`, `WW`, `HEATING_WW`; other codes read appear as
  `UNKNOWN_0x..`.

[pyvcontrol]: https://github.com/joppi588/pyvcontrol (pyvcontrol by Jochen Schmähling)
[vcontrold]: https://github.com/openv (vcontrold)
[SHNGpyPlugin]: https://github.com/sisamiwe/myplugins/tree/master/viessmann (SmartHomeNG python Plugin)
[packaging guide]: https://packaging.python.org
[distribution tutorial]: https://packaging.python.org/tutorials/packaging-projects/
[src]: https://github.com/
[rst]: http://docutils.sourceforge.net/rst.html
[md]: https://tools.ietf.org/html/rfc7764#section-3.5 "CommonMark variant"
[md use]: https://packaging.python.org/specifications/core-metadata/#description-content-type-optional
