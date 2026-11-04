"""Vitocal Optolink: Viessmann Vitocal heat pumps via the pyvcontrol REST API."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import VitocalApiAuthError, VitocalApiClient, VitocalApiError
from .const import CONF_BASE_PATH, CONF_TOKEN
from .coordinator import VitocalConfigEntry, VitocalCoordinator, VitocalRuntimeData
from .discovery import build_specs

PLATFORMS = [Platform.BINARY_SENSOR, Platform.NUMBER, Platform.SENSOR]


def create_client(hass: HomeAssistant, data: dict) -> VitocalApiClient:
    return VitocalApiClient(
        async_get_clientsession(hass),
        data[CONF_HOST],
        data[CONF_PORT],
        data[CONF_BASE_PATH],
        data.get(CONF_TOKEN),
    )


async def async_setup_entry(hass: HomeAssistant, entry: VitocalConfigEntry) -> bool:
    client = create_client(hass, dict(entry.data))
    try:
        info = await client.info()
        commands = await client.commands()
    except VitocalApiAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except VitocalApiError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = VitocalCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = VitocalRuntimeData(
        coordinator=coordinator,
        info=info,
        specs=build_specs(commands, coordinator.data),
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VitocalConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(hass: HomeAssistant, entry: VitocalConfigEntry) -> None:
    """Options changed (scan interval): reload."""
    await hass.config_entries.async_reload(entry.entry_id)
