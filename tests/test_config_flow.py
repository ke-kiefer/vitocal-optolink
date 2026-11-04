"""Config, reauth, reconfigure and options flow."""

from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.vitocal_optolink.const import (
    CONF_BASE_PATH,
    CONF_SCAN_INTERVAL,
    CONF_TOKEN,
    CONF_WRITE_DELAY,
    DOMAIN,
)

from .conftest import BASE_URL, DEVICE_RAW, ENTRY_DATA, HOST, INFO, setup

USER_INPUT = {CONF_NAME: "Vitocal 200-A", **ENTRY_DATA}


async def start(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    return result


async def test_user_flow(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(BASE_URL + "info", json=INFO)
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**USER_INPUT, CONF_TOKEN: ""})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Vitocal 200-A"
    assert result["data"] == ENTRY_DATA  # empty token is not stored
    assert result["result"].unique_id == DEVICE_RAW


async def test_token_is_sent(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(BASE_URL + "info", json=INFO)
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**USER_INPUT, CONF_TOKEN: "geheim"})
    assert result["data"][CONF_TOKEN] == "geheim"
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == "Bearer geheim"


async def test_errors(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    for status, body, error in (
        (503, {"message": "No connection to viessmann device", "status": "error"}, "cannot_connect"),
        (503, {"message": "busy", "status": "busy"}, "busy"),
        (401, {"message": "Token missing or wrong", "status": "error"}, "invalid_auth"),
        (200, {"something": "else"}, "not_pyvcontrol"),
    ):
        aioclient_mock.clear_requests()
        aioclient_mock.get(BASE_URL + "info", status=status, json=body, headers={"Retry-After": "0"})
        result = await start(hass)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": error}, error


async def test_already_configured(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker,
                                  entry: MockConfigEntry) -> None:
    aioclient_mock.get(BASE_URL + "info", json=INFO)
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_TOKEN: "neu"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_TOKEN] == "neu"
    assert entry.data[CONF_HOST] == HOST


async def test_reconfigure_other_device(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker,
                                        entry: MockConfigEntry) -> None:
    other = {**INFO, "device": {**INFO["device"], "raw": "204c041900000000"}}
    aioclient_mock.get("http://192.0.2.20:5000/api/vcontrol/info", json=other)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**ENTRY_DATA, CONF_HOST: "192.0.2.20"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert entry.data[CONF_HOST] == HOST


async def test_reconfigure_new_address(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker,
                                       entry: MockConfigEntry) -> None:
    aioclient_mock.get("http://192.0.2.20:5001/api/vcontrol/info", json=INFO)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.20", CONF_PORT: 5001, CONF_BASE_PATH: "/api/vcontrol/"})
    assert result["reason"] == "reconfigure_successful"
    assert (entry.data[CONF_HOST], entry.data[CONF_PORT]) == ("192.0.2.20", 5001)


async def test_options(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    # defaults shown in the form
    defaults = {str(k): k.default() for k in result["data_schema"].schema}
    assert defaults == {CONF_SCAN_INTERVAL: 60, CONF_WRITE_DELAY: 3}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 120.0, CONF_WRITE_DELAY: 5.0})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_SCAN_INTERVAL: 120, CONF_WRITE_DELAY: 5}
    await hass.async_block_till_done()
    assert entry.runtime_data.coordinator.update_interval.total_seconds() == 120
