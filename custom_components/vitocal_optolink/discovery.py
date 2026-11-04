"""Derives Home Assistant entities from the command definitions of the pyvcontrol API.

Rules (see doc/PLAN_HA_Integration.md of pyvcontrol):
- Function calls (access_mode X) and inactive commands get no entity.
- Writable only: access_mode RW with a numeric data type and min_value/max_value -> number.
  Everything else is read-only, also RW enums (WWeinmal: encoding of 0xB020 not clarified).
- An R command that shares its address with an RW command (6000) is left out; the number shows it.
- measurement "binary" -> binary_sensor, everything else -> sensor.
- Energy without state_class from the API is a rolling 12-month sum: it can drop, so it gets
  state_class measurement and no device class (total_increasing would count every drop as a reset).
- Entries of /commands/all that are not commands (weekly energy) bring their own measurement and
  state_class.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.number import NumberDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import Platform

from .const import COMMAND_HINTS, ENUM_OPTIONS, NUMERIC_TYPES, CommandHints

SENSOR_DEVICE_CLASSES = {
    "temperature": SensorDeviceClass.TEMPERATURE,
    "power": SensorDeviceClass.POWER,
    "energy": SensorDeviceClass.ENERGY,
    "pressure": SensorDeviceClass.PRESSURE,
    "duration": SensorDeviceClass.DURATION,
}

NUMBER_DEVICE_CLASSES = {
    "temperature": NumberDeviceClass.TEMPERATURE,
}


@dataclass
class EntitySpec:
    """Everything needed to create one entity."""

    key: str  # command name in the API
    platform: Platform
    name: str
    unit: str | None = None
    device_class: Any = None
    state_class: SensorStateClass | None = None
    options: list[str] | None = None  # enum sensors
    diagnostic: bool = False
    icon: str | None = None
    precision: int | None = None
    enabled: bool = True
    # number entities
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _unit(raw_unit: str | None, hints: CommandHints | None) -> str | None:
    if hints and hints.unit:
        return hints.unit
    return raw_unit or None


def is_writable(command: dict[str, Any]) -> bool:
    return (
        command.get("access_mode") == "RW"
        and command.get("data_type") in NUMERIC_TYPES
        and command.get("min_value") is not None
        and command.get("max_value") is not None
    )


def build_specs(commands: list[dict[str, Any]], values: dict[str, dict[str, Any]]) -> list[EntitySpec]:
    """Entity specs for the active commands plus the extra entries of /commands/all."""
    active = [c for c in commands if c.get("active") and c.get("access_mode") != "X"]
    rw_addresses = {c["address"].lower() for c in active if c.get("access_mode") == "RW"}

    specs: list[EntitySpec] = []
    known: set[str] = set()
    for command in active:
        name = command["name"]
        known.add(name)
        if command.get("access_mode") == "R" and command["address"].lower() in rw_addresses:
            continue
        specs.append(_command_spec(command))

    # entries that are not commands, e.g. EnergieWoche_*, ArbeitszahlWoche_*
    for key, entry in values.items():
        if key in known or "measurement" not in entry:
            continue
        specs.append(_value_spec(key, entry))
    return specs


def _command_spec(command: dict[str, Any]) -> EntitySpec:
    key = command["name"]
    hints = COMMAND_HINTS.get(key)
    measurement = command.get("measurement") or ""
    unit = _unit(command.get("unit"), hints)
    spec = EntitySpec(
        key=key,
        platform=Platform.SENSOR,
        name=hints.name if hints else key,
        unit=unit,
        diagnostic=bool(hints and hints.diagnostic),
        icon=hints.icon if hints else None,
        precision=hints.precision if hints else None,
        enabled=hints.enabled if hints else True,
    )
    no_device_class = bool(hints and hints.no_device_class)

    if is_writable(command):
        spec.platform = Platform.NUMBER
        spec.min_value = float(command["min_value"])
        spec.max_value = float(command["max_value"])
        spec.step = (hints.step if hints and hints.step else 0.1)
        if not no_device_class:
            spec.device_class = NUMBER_DEVICE_CLASSES.get(measurement)
        return spec

    if measurement == "binary":
        spec.platform = Platform.BINARY_SENSOR
        spec.device_class = BinarySensorDeviceClass.RUNNING
        spec.unit = None
        return spec

    if command.get("data_type") in ENUM_OPTIONS:
        spec.device_class = SensorDeviceClass.ENUM
        spec.options = list(ENUM_OPTIONS[command["data_type"]])
        spec.unit = None
        spec.precision = None
        return spec

    _apply_measurement(spec, measurement, None, no_device_class)
    return spec


def _value_spec(key: str, entry: dict[str, Any]) -> EntitySpec:
    hints = COMMAND_HINTS.get(key)
    spec = EntitySpec(
        key=key,
        platform=Platform.SENSOR,
        name=hints.name if hints else key,
        unit=_unit(entry.get("unit"), hints),
        diagnostic=bool(hints and hints.diagnostic),
        icon=hints.icon if hints else None,
        precision=hints.precision if hints else None,
        enabled=hints.enabled if hints else True,
    )
    _apply_measurement(spec, entry.get("measurement") or "", entry.get("state_class"),
                       bool(hints and hints.no_device_class))
    return spec


def _apply_measurement(spec: EntitySpec, measurement: str, state_class: str | None, no_device_class: bool) -> None:
    if measurement == "energy" and state_class is None:
        # rolling 12-month sum, may drop: no energy device class, statistics as measurement
        spec.state_class = SensorStateClass.MEASUREMENT
        return
    if measurement == "duration":
        # operating hours only grow
        spec.device_class = SensorDeviceClass.DURATION
        spec.state_class = SensorStateClass.TOTAL_INCREASING
        return
    if not no_device_class:
        spec.device_class = SENSOR_DEVICE_CLASSES.get(measurement)
    spec.state_class = SensorStateClass(state_class) if state_class else SensorStateClass.MEASUREMENT
