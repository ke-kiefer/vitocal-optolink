"""Polls /commands/all of the pyvcontrol API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import VitocalApiAuthError, VitocalApiClient, VitocalApiError
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN
from .discovery import EntitySpec

_LOGGER = logging.getLogger(__name__)

type VitocalConfigEntry = ConfigEntry[VitocalRuntimeData]


@dataclass
class VitocalRuntimeData:
    coordinator: VitocalCoordinator
    info: dict[str, Any]
    specs: list[EntitySpec]


class VitocalCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Holds the latest /commands/all response: command name -> {raw, unit, value} or {error}."""

    config_entry: VitocalConfigEntry

    def __init__(self, hass: HomeAssistant, entry: VitocalConfigEntry, client: VitocalApiClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        try:
            return await self.client.read_all()
        except VitocalApiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except VitocalApiError as err:
            raise UpdateFailed(str(err)) from err

    def set_value(self, key: str, raw: Any) -> None:
        """Takes a value confirmed by a write without waiting for the next poll."""
        if self.data is None:
            return
        entry = dict(self.data.get(key) or {"command": key})
        entry.pop("error", None)
        entry["raw"] = raw
        self.async_set_updated_data({**self.data, key: entry})
