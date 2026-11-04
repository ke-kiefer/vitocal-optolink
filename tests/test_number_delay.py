"""Collecting setpoint changes before writing (option write_delay, default 3 s)."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.components.number import ATTR_VALUE, DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from custom_components.vitocal_optolink.const import CONF_WRITE_DELAY, DEFAULT_WRITE_DELAY

from .conftest import BASE_URL, setup

HOT_WATER = "number.vitocal_200_a_warmwasser_soll"  # 55.0 in the fixture


def call(hass: HomeAssistant, value: float) -> asyncio.Task:
    """set_value as the frontend sends it for each click on an arrow; returns the running call.

    A plain asyncio task: hass.async_block_till_done() would wait for a tracked task in real
    time, so the write delay would expire while waiting.
    """
    return asyncio.create_task(
        hass.services.async_call(
            NUMBER_DOMAIN, SERVICE_SET_VALUE, {ATTR_ENTITY_ID: HOT_WATER, ATTR_VALUE: value}, blocking=True
        )
    )


async def settle() -> None:
    """Lets the started calls run up to the point where they wait for the delay."""
    for _ in range(20):
        await asyncio.sleep(0)


def puts(api: AiohttpClientMocker) -> list:
    return [c for c in api.mock_calls if c[0] == "PUT"]


async def wait(hass: HomeAssistant, seconds: float) -> None:
    """Fires the timers due within `seconds`. No async_block_till_done(): the service call runs
    in a task tracked by hass, so it would wait in real time until the write delay is over."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await settle()


def answer(api: AiohttpClientMocker, value: float, status: int = 200, **body) -> None:
    api.put(BASE_URL + "command/SolltempWarmwasser", status=status, json={
        "command": "SolltempWarmwasser", "value": value, "previous": 55.0, "changed": True,
        "unit": "°C", "status": "success", **body})


async def test_clicks_are_written_once(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    answer(api, 58.0)
    await setup(hass, entry)
    tasks = [call(hass, v) for v in (56, 57, 58)]
    await settle()
    # shown at once, nothing sent yet
    assert float(hass.states.get(HOT_WATER).state) == 58.0
    assert puts(api) == []

    await wait(hass, DEFAULT_WRITE_DELAY + 1)
    await asyncio.gather(*tasks)
    assert [c[2] for c in puts(api)] == [{"value": 58}]
    assert float(hass.states.get(HOT_WATER).state) == 58.0


async def test_each_click_restarts_the_delay(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    # 30 s: large margin, because the test itself takes real time between the steps
    hass.config_entries.async_update_entry(entry, options={CONF_WRITE_DELAY: 30})
    answer(api, 57.0)
    await setup(hass, entry)
    first = call(hass, 56)
    await settle()
    await wait(hass, 20)
    assert puts(api) == []
    second = call(hass, 57)  # restarts the 30 s
    await settle()
    await wait(hass, 20)
    assert puts(api) == []
    await wait(hass, 31)
    await asyncio.gather(first, second)
    assert [c[2] for c in puts(api)] == [{"value": 57}]


async def test_back_to_the_current_value_sends_nothing(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    await setup(hass, entry)
    tasks = [call(hass, v) for v in (56, 57, 56, 55)]
    await settle()
    await wait(hass, DEFAULT_WRITE_DELAY + 1)
    await asyncio.gather(*tasks)
    assert puts(api) == []
    assert float(hass.states.get(HOT_WATER).state) == 55.0


async def test_error_reaches_the_latest_call(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    api.put(BASE_URL + "command/SolltempWarmwasser", status=503,
            json={"message": "No connection to viessmann device", "status": "error"})
    await setup(hass, entry)
    first, latest = call(hass, 56), call(hass, 57)
    await settle()
    await wait(hass, DEFAULT_WRITE_DELAY + 1)
    await first  # overtaken by the latest value: no error of its own
    with pytest.raises(HomeAssistantError, match="Schreiben fehlgeschlagen"):
        await latest
    # display goes back to the confirmed value
    assert float(hass.states.get(HOT_WATER).state) == 55.0


async def test_poll_does_not_hide_pending_value(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    answer(api, 50.0)
    await setup(hass, entry)
    task = call(hass, 50)
    await settle()
    await entry.runtime_data.coordinator.async_refresh()  # still 55.0 at the heating
    assert float(hass.states.get(HOT_WATER).state) == 50.0
    await wait(hass, DEFAULT_WRITE_DELAY + 1)
    await task
    assert len(puts(api)) == 1


async def test_reload_writes_pending_value(hass: HomeAssistant, api, entry: MockConfigEntry) -> None:
    answer(api, 50.0)
    await setup(hass, entry)
    task = call(hass, 50)
    await settle()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await task
    assert [c[2] for c in puts(api)] == [{"value": 50}]
