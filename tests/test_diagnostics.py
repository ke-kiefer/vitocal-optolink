"""Diagnostics download must not contain the token."""

from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from homeassistant.core import HomeAssistant

from custom_components.vitocal_optolink.const import CONF_TOKEN

from .conftest import setup


async def test_diagnostics(hass: HomeAssistant, hass_client: ClientSessionGenerator, api,
                           entry: MockConfigEntry) -> None:
    hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_TOKEN: "geheim"})
    await setup(hass, entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert result["entry"][CONF_TOKEN] == "**REDACTED**"
    assert "geheim" not in str(result)
    assert result["info"]["device"]["data_point_list"] == "CU401B_A"
    assert any(e["key"] == "SolltempWarmwasser" and e["platform"] == "number" for e in result["entities"])
