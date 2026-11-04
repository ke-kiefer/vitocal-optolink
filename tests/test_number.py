"""Writing setpoints through PUT /command/<name>."""

from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.components.number import ATTR_VALUE, DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.vitocal_optolink.const import CONF_WRITE_DELAY

from .conftest import BASE_URL, setup

HOT_WATER = "number.vitocal_200_a_warmwasser_soll"


@pytest.fixture(autouse=True)
def write_at_once(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """These tests write without delay; collecting values is tested in test_number_delay.py."""
    hass.config_entries.async_update_entry(entry, options={CONF_WRITE_DELAY: 0})


async def set_value(hass: HomeAssistant, entity_id: str, value: float) -> None:
    await hass.services.async_call(
        NUMBER_DOMAIN, SERVICE_SET_VALUE, {ATTR_ENTITY_ID: entity_id, ATTR_VALUE: value}, blocking=True
    )


def put_calls(aioclient_mock: AiohttpClientMocker) -> list:
    return [call for call in aioclient_mock.mock_calls if call[0] == "PUT"]


async def test_write(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    api.put(BASE_URL + "command/SolltempWarmwasser", json={
        "command": "SolltempWarmwasser", "value": 50.0, "previous": 55.0, "changed": True,
        "unit": "°C", "status": "success"})
    await setup(hass, entry)
    await set_value(hass, HOT_WATER, 50)
    (call,) = put_calls(api)
    assert call[2] == {"value": 50}
    # value read back by the API, without waiting for the next poll
    assert float(hass.states.get(HOT_WATER).state) == 50.0


async def test_write_decimal(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    api.put(BASE_URL + "command/HKLNeigung", json={
        "command": "HKLNeigung", "value": 0.4, "previous": 0.3, "changed": True, "unit": "", "status": "success"})
    await setup(hass, entry)
    await set_value(hass, "number.vitocal_200_a_heizkennlinie_neigung", 0.4)
    assert put_calls(api)[0][2] == {"value": 0.4}


async def test_rejected_value(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    api.put(BASE_URL + "command/SolltempWarmwasser", status=400,
            json={"message": "SolltempWarmwasser must be between 10 and 60, got 61", "status": "error"})
    await setup(hass, entry)
    with pytest.raises(ServiceValidationError, match="between 10 and 60"):
        await set_value(hass, HOT_WATER, 60)  # within the entity limits, rejected by the API


async def test_read_back_differs(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    api.put(BASE_URL + "command/SolltempWarmwasser", status=502, json={
        "command": "SolltempWarmwasser", "value": 55.0, "previous": 55.0, "changed": True, "requested": 50.0,
        "status": "error", "message": "Value read back after writing differs from the requested value"})
    await setup(hass, entry)
    polls = sum(1 for call in api.mock_calls if call[1].path.endswith("commands/all"))
    with pytest.raises(HomeAssistantError, match="weicht ab"):
        await set_value(hass, HOT_WATER, 50)
    await hass.async_block_till_done()
    assert sum(1 for call in api.mock_calls if call[1].path.endswith("commands/all")) == polls + 1


async def test_busy(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    api.put(BASE_URL + "command/SolltempWarmwasser", status=503, headers={"Retry-After": "0"},
            json={"message": "Optolink interface busy, lock not free after 30.0s", "status": "busy"})
    await setup(hass, entry)
    with pytest.raises(HomeAssistantError, match="belegt"):
        await set_value(hass, HOT_WATER, 50)
    assert len(put_calls(api)) == 2  # one retry after Retry-After


async def test_value_outside_entity_limits(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    with pytest.raises(ServiceValidationError):
        await set_value(hass, HOT_WATER, 61)
    assert put_calls(api) == []
