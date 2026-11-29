"""Setup and entity mapping with the real command list of the Vitocal 200-A."""

from __future__ import annotations

from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.vitocal_optolink.const import DOMAIN

from .conftest import BASE_URL, DEVICE_RAW, INFO, mock_api, setup

# entity ids of the YAML REST sensors used before; they must stay the same
LEGACY_ENTITY_IDS = [
    "sensor.vitocal_200_a_aussentemperatur",
    "sensor.vitocal_200_a_heissgasdruck",
    "sensor.vitocal_200_a_heissgastemperatur",
    "sensor.vitocal_200_a_heizenergie",
    "sensor.vitocal_200_a_heizwarme",
    "sensor.vitocal_200_a_leistungsanforderung",
    "sensor.vitocal_200_a_rucklauf_primar",
    "sensor.vitocal_200_a_rucklauftemperatur",
    "sensor.vitocal_200_a_sauggasdruck",
    "sensor.vitocal_200_a_sauggastemperatur",
    "sensor.vitocal_200_a_verdichterleistung",
    "sensor.vitocal_200_a_vorlauf_primar",
    "sensor.vitocal_200_a_vorlauftemperatur",
    "sensor.vitocal_200_a_vorlauftemperatur_soll",
    "sensor.vitocal_200_a_warmwassertemp_oben",
    "sensor.vitocal_200_a_ww_energie",
    "sensor.vitocal_200_a_ww_warme",
]


async def test_legacy_entity_ids(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    missing = [e for e in LEGACY_ENTITY_IDS if hass.states.get(e) is None]
    assert not missing


async def test_values(hass: HomeAssistant, api, entry: MockConfigEntry, values: dict[str, Any]) -> None:
    await setup(hass, entry)
    outside = hass.states.get("sensor.vitocal_200_a_aussentemperatur")
    assert float(outside.state) == values["Aussentemperatur"]["raw"]
    assert outside.attributes["unit_of_measurement"] == "°C"
    assert outside.attributes["device_class"] == "temperature"
    assert outside.attributes["state_class"] == "measurement"

    assert float(hass.states.get("sensor.vitocal_200_a_heissgasdruck").state) == values["DruckHeissgas"]["raw"]
    assert hass.states.get("sensor.vitocal_200_a_verdichterleistung").attributes["device_class"] == "power"
    assert hass.states.get("sensor.vitocal_200_a_laufzeit_verdichter").attributes["state_class"] == "total_increasing"


async def test_rolling_counters_are_not_total_increasing(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    """0x1640..0x1670 are rolling 12-month sums; total_increasing would count every drop as a reset."""
    await setup(hass, entry)
    for entity_id in ("sensor.vitocal_200_a_heizwarme", "sensor.vitocal_200_a_heizenergie",
                      "sensor.vitocal_200_a_ww_warme", "sensor.vitocal_200_a_ww_energie"):
        attributes = hass.states.get(entity_id).attributes
        assert attributes["state_class"] == "measurement", entity_id
        assert "device_class" not in attributes, entity_id
        assert attributes["unit_of_measurement"] == "kWh"


async def test_weekly_energy_for_energy_dashboard(hass: HomeAssistant, api, entry: MockConfigEntry,
                                                  values: dict[str, Any]) -> None:
    await setup(hass, entry)
    state = hass.states.get("sensor.vitocal_200_a_strom_gesamt_woche")
    assert float(state.state) == values["EnergieWoche_Gesamt_Strom"]["raw"]
    assert state.attributes["device_class"] == "energy"
    assert state.attributes["state_class"] == "total_increasing"
    assert state.attributes["week"] == values["EnergieWoche_Gesamt_Strom"]["week"]
    factor = hass.states.get("sensor.vitocal_200_a_arbeitszahl_gesamt_woche")
    assert factor.attributes["state_class"] == "measurement"


async def test_writable_only_with_limits(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    numbers = sorted(hass.states.async_entity_ids("number"))
    assert numbers == [
        "number.vitocal_200_a_heizkennlinie_neigung",
        "number.vitocal_200_a_heizkennlinie_niveau",
        "number.vitocal_200_a_raumtemperatur_soll_hk1",
        "number.vitocal_200_a_warmwasser_soll",
    ]
    hot_water = hass.states.get("number.vitocal_200_a_warmwasser_soll")
    assert (hot_water.attributes["min"], hot_water.attributes["max"], hot_water.attributes["step"]) == (10, 60, 1)
    assert hass.states.get("number.vitocal_200_a_heizkennlinie_neigung").attributes["step"] == 0.1
    # no switch: the encoding of 0xB020 (WWeinmal) is not clarified, so it is shown read-only
    assert hass.states.async_entity_ids("switch") == []
    assert hass.states.get("sensor.vitocal_200_a_warmwasser_einmalig").state == "off"
    # hysteresis is RW without limits in the API config: read-only
    assert hass.states.get("sensor.vitocal_200_a_hysterese_vorlauf_aus") is not None


async def test_shared_address_has_one_entity(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    """0x6000 exists as WWSollTemperatur (R) and SolltempWarmwasser (RW): only the number."""
    await setup(hass, entry)
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{DEVICE_RAW}_WWSollTemperatur") is None
    assert registry.async_get_entity_id("number", DOMAIN, f"{DEVICE_RAW}_SolltempWarmwasser") is not None


async def test_enum_and_binary(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    mode = hass.states.get("sensor.vitocal_200_a_betriebsmodus")
    assert mode.state == "heating_ww"
    assert mode.attributes["options"] == ["off", "ww", "heating_ww"]
    assert hass.states.get("binary_sensor.vitocal_200_a_heizstab_stufe_1").state == STATE_OFF


async def test_enum_state_is_lower_case(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker,
                                       entry: MockConfigEntry, values: dict[str, Any]) -> None:
    """The API returns On/Off and OFF/WW/HEATING_WW; HA needs lower-case states for translations."""
    values["WWeinmal"] = {**values["WWeinmal"], "raw": "On", "value": "On"}
    mock_api(aioclient_mock, values)
    await setup(hass, entry)
    once = hass.states.get("sensor.vitocal_200_a_warmwasser_einmalig")
    assert once.state == "on"
    assert once.attributes["options"] == ["off", "manual", "on"]


async def test_device(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    device_id = er.async_get(hass).async_get("sensor.vitocal_200_a_aussentemperatur").device_id
    device = dr.async_get(hass).async_get(device_id)
    assert (DOMAIN, DEVICE_RAW) in device.identifiers
    assert device.name == "Vitocal 200-A"
    assert device.manufacturer == "Viessmann"
    assert device.model == "Vitotronic 200 WO1C"
    assert device.model_id == "CU401B_A"
    assert device.sw_version == f"{INFO['device']['software_index']} ({INFO['device']['developer_version']})"


async def test_diagnostic_entities(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    registry = er.async_get(hass)
    assert registry.async_get("sensor.vitocal_200_a_sauggasdruck").entity_category == "diagnostic"
    # disabled by default
    factor = registry.async_get_entity_id("sensor", DOMAIN, f"{DEVICE_RAW}_FaktorEnergiebilanz")
    assert registry.async_get(factor).disabled_by is er.RegistryEntryDisabler.INTEGRATION


async def test_rejected_command_is_unavailable(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker,
                                               entry: MockConfigEntry, values: dict[str, Any]) -> None:
    values["DruckSauggas"] = {"command": "DruckSauggas", "error": "read DruckSauggas (B410, 3 bytes) returned an error"}
    values["TempSauggas"] = {**values["TempSauggas"], "raw": None, "value": None}
    mock_api(aioclient_mock, values)
    await setup(hass, entry)
    assert hass.states.get("sensor.vitocal_200_a_sauggasdruck").state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.vitocal_200_a_sauggastemperatur").state == STATE_UNKNOWN
    assert hass.states.get("sensor.vitocal_200_a_aussentemperatur").state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)


async def test_unknown_operating_mode(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker,
                                      entry: MockConfigEntry, values: dict[str, Any]) -> None:
    values["Betriebsmodus"] = {**values["Betriebsmodus"], "raw": "UNKNOWN_0x03"}
    mock_api(aioclient_mock, values)
    await setup(hass, entry)
    assert hass.states.get("sensor.vitocal_200_a_betriebsmodus").state == STATE_UNKNOWN


async def test_api_down_retries_setup(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker,
                                      entry: MockConfigEntry) -> None:
    aioclient_mock.get(BASE_URL + "info", status=503,
                       json={"message": "No connection to viessmann device", "status": "error"})
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_wrong_token_starts_reauth(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker,
                                         entry: MockConfigEntry) -> None:
    aioclient_mock.get(BASE_URL + "info", status=401, json={"message": "Token missing or wrong", "status": "error"})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_unload(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
