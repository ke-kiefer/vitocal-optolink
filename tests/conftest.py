"""Fixtures: the pyvcontrol API is simulated with real responses of the Vitocal 200-A (tests/fixtures)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant

from custom_components.vitocal_optolink.const import CONF_BASE_PATH, DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"
HOST = "192.0.2.10"  # documentation address (RFC 5737)
BASE_URL = f"http://{HOST}:5000/api/vcontrol/"
ENTRY_DATA = {CONF_HOST: HOST, CONF_PORT: 5000, CONF_BASE_PATH: "/api/vcontrol/"}


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


INFO = load("info.json")
DEVICE_RAW = INFO["device"]["raw"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Loads custom_components/ in every test."""


@pytest.fixture
def values() -> dict[str, Any]:
    """/commands/all, can be changed per test before setup."""
    return load("commands_all.json")


def mock_api(aioclient_mock: AiohttpClientMocker, values: dict[str, Any]) -> AiohttpClientMocker:
    """Registers the read endpoints; the response is fixed at this point, change values before."""
    aioclient_mock.get(BASE_URL + "info", json=INFO)
    aioclient_mock.get(BASE_URL + "commands", json=load("commands.json"))
    aioclient_mock.get(BASE_URL + "commands/all", json=values)
    return aioclient_mock


@pytest.fixture
def api(aioclient_mock: AiohttpClientMocker, values: dict[str, Any]) -> AiohttpClientMocker:
    return mock_api(aioclient_mock, values)


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    config_entry = MockConfigEntry(
        domain=DOMAIN, title="Vitocal 200-A", unique_id=DEVICE_RAW, data=dict(ENTRY_DATA)
    )
    config_entry.add_to_hass(hass)
    return config_entry


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
