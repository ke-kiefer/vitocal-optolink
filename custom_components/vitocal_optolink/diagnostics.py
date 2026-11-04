"""Diagnostics download: device identification, entity mapping and the last values."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN
from .coordinator import VitocalConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: VitocalConfigEntry) -> dict[str, Any]:
    runtime = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_TOKEN}),
        "options": dict(entry.options),
        "info": runtime.info,
        "entities": [
            {k: (str(v) if v is not None and not isinstance(v, (int, float, bool, str, list)) else v)
             for k, v in asdict(spec).items()}
            for spec in runtime.specs
        ],
        "values": runtime.coordinator.data,
    }
