"""Simulated pyvcontrol API for trying the integration without the heat pump.

Serves the responses in tests/fixtures (real values of the Vitocal 200-A) and accepts writes
like the real API (RW, numeric, min/max), but only changes them in memory.

    python scripts/mock_api.py [--port 5050]

Then add the integration in Home Assistant with host 127.0.0.1, port 5050.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from aiohttp import web

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
BASE = "/api/vcontrol/"
NUMERIC_TYPES = {"IS10", "IU10", "IUNON", "IU3600"}
# one Optolink round trip takes a while; /commands/all about 7 s on the real device
DELAY_READ_ALL = 2.0
DELAY_SINGLE = 0.3


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


INFO = load("info.json")
COMMANDS = load("commands.json")
VALUES = load("commands_all.json")
BY_NAME = {c["name"]: c for c in COMMANDS if c.get("active")}


def log(text: str) -> None:
    print(text, flush=True)


async def info(request: web.Request) -> web.Response:
    await asyncio.sleep(DELAY_SINGLE)
    return web.json_response(INFO)


async def status(request: web.Request) -> web.Response:
    return web.json_response({"message": "Connectiviy test successful", "status": "success"})


async def commands(request: web.Request) -> web.Response:
    return web.json_response(COMMANDS)


async def read_all(request: web.Request) -> web.Response:
    await asyncio.sleep(DELAY_READ_ALL)
    log(f"GET  commands/all  (Aussentemperatur {VALUES['Aussentemperatur']['raw']} °C)")
    return web.json_response(VALUES)


def error(message: str, status: int) -> web.Response:
    return web.json_response({"message": message, "status": "error"}, status=status)


async def write(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    command = BY_NAME.get(name)
    if command is None:
        return web.json_response({"message": "Command not found!", "status": "error", "http_code": 404}, status=404)
    if command.get("access_mode") != "RW":
        return error(f"{name} is read-only", 403)
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or "value" not in body:
        return error('Send a JSON body like {"value": 45.0}', 400)
    value = body["value"]
    if command.get("data_type") in NUMERIC_TYPES:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return error(f"{name} needs a number, got {value!r}", 400)
        low, high = command.get("min_value"), command.get("max_value")
        if low is None or high is None:
            return error(f"{name} has no min_value/max_value in viCommands.json, writing is blocked", 400)
        if not low <= value <= high:
            return error(f"{name} must be between {low} and {high}, got {value}", 400)
        value = round(float(value), 1)
    await asyncio.sleep(DELAY_SINGLE * 3)  # read, write, read back

    previous = VALUES.get(name, {}).get("raw")
    changed = previous != value
    # commands sharing the address show the new value too (6000: WWSollTemperatur)
    for other in BY_NAME.values():
        if other["address"].lower() == command["address"].lower() and other["name"] in VALUES:
            entry = VALUES[other["name"]]
            entry["raw"] = value
            entry["value"] = f"{value}{entry.get('unit', '')}"
    log(f"PUT  {name} = {value}  (before {previous}, {'written' if changed else 'unchanged'}) "
        "-- simulated only, nothing sent to the heat pump")
    return web.json_response({"command": name, "value": value, "previous": previous, "changed": changed,
                              "unit": command.get("unit", ""), "status": "success"})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=5050)
    args = parser.parse_args()
    app = web.Application()
    app.add_routes([
        web.get(BASE + "status", status),
        web.get(BASE + "info", info),
        web.get(BASE + "commands", commands),
        web.get(BASE + "commands/all", read_all),
        web.put(BASE + "command/{name}", write),
    ])
    log(f"Simulierte pyvcontrol-API auf http://127.0.0.1:{args.port}{BASE} (Daten aus {FIXTURES})")
    web.run_app(app, host="127.0.0.1", port=args.port, print=None)


if __name__ == "__main__":
    main()
