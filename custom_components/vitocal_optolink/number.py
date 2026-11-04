"""Writable setpoints: only commands with access_mode RW, a numeric type and min/max limits.

Writing goes through PUT /command/<name>. The API reads first, writes only if the value differs
and reads back; the value read back becomes the new state immediately.

Changes are collected for write_delay seconds (options) before one PUT is sent: clicking the
arrows of a number box sends one value per click, and every PUT occupies the Optolink interface
and may write the controller's EEPROM. The new value is shown at once; if it ends up equal to
the confirmed value, nothing is sent. The latest call waits for the write and gets its error;
calls overtaken by a newer value return without error.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
import logging

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import Platform
from homeassistant.core import CALLBACK_TYPE, HassJob, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .api import VitocalApiAuthError, VitocalApiBusy, VitocalApiError, VitocalApiValueError, VitocalApiVerifyError
from .const import CONF_WRITE_DELAY, DEFAULT_WRITE_DELAY
from .coordinator import VitocalConfigEntry
from .discovery import EntitySpec
from .entity import VitocalEntity

_LOGGER = logging.getLogger(__name__)

# set_value calls must not wait for each other, otherwise they could not be collected
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: VitocalConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(
        VitocalNumber(entry, spec) for spec in entry.runtime_data.specs if spec.platform == Platform.NUMBER
    )


def _to_api(value: float) -> float | int:
    """The heating stores one decimal; integers are sent without fraction."""
    value = round(float(value), 1)
    return int(value) if value.is_integer() else value


class VitocalNumber(VitocalEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, entry: VitocalConfigEntry, spec: EntitySpec) -> None:
        super().__init__(entry, spec)
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_device_class = spec.device_class
        self._attr_native_min_value = spec.min_value
        self._attr_native_max_value = spec.max_value
        self._attr_native_step = spec.step
        self._pending: float | None = None  # value waiting to be written
        self._waiter: asyncio.Future[None] | None = None  # set_value call that waits for it
        self._cancel_timer: CALLBACK_TYPE | None = None
        self._flush_job = HassJob(self._async_timer_fired, cancel_on_shutdown=True)

    @property
    def _write_delay(self) -> float:
        return float(self.coordinator.config_entry.options.get(CONF_WRITE_DELAY, DEFAULT_WRITE_DELAY))

    @property
    def native_value(self) -> float | None:
        return self._pending if self._pending is not None else self.raw

    async def async_set_native_value(self, value: float) -> None:
        if self._write_delay <= 0:
            await self._async_write(value)
            return

        self._pending = value
        self.async_write_ha_state()
        if self._cancel_timer:
            self._cancel_timer()
        self._cancel_timer = async_call_later(self.hass, self._write_delay, self._flush_job)

        # only the latest call reports the outcome of the write
        if self._waiter and not self._waiter.done():
            self._waiter.set_result(None)
        self._waiter = waiter = self.hass.loop.create_future()
        await waiter

    async def _async_timer_fired(self, _now: datetime) -> None:
        self._cancel_timer = None
        await self._async_flush()

    async def _async_flush(self) -> None:
        value, waiter = self._pending, self._waiter
        self._waiter = None
        if value is None:
            return
        try:
            if self.raw is not None and _to_api(value) == _to_api(self.raw):
                _LOGGER.debug("%s: %s is the current value, nothing to write", self.spec.key, value)
            else:
                await self._async_write(value)
        except HomeAssistantError as err:
            if self._pending == value:
                # back to the confirmed value
                self._pending = None
                self.async_write_ha_state()
            if waiter and not waiter.done():
                waiter.set_exception(err)
            else:
                _LOGGER.error("%s", err)
            return
        if self._pending == value:  # not changed again while writing
            self._pending = None
            self.async_write_ha_state()
        if waiter and not waiter.done():
            waiter.set_result(None)

    async def async_will_remove_from_hass(self) -> None:
        """Writes a collected value instead of dropping it (reload, options changed)."""
        if self._cancel_timer:
            self._cancel_timer()
            self._cancel_timer = None
            await self._async_flush()
        await super().async_will_remove_from_hass()

    async def _async_write(self, value: float) -> None:
        send = _to_api(value)
        try:
            result = await self.coordinator.client.write(self.spec.key, send)
        except VitocalApiValueError as err:
            raise ServiceValidationError(f"{self.name}: {err}") from err
        except VitocalApiVerifyError as err:
            await self.coordinator.async_request_refresh()
            raise HomeAssistantError(f"{self.name}: Wert nach dem Schreiben weicht ab ({err})") from err
        except VitocalApiBusy as err:
            raise HomeAssistantError(f"{self.name}: Optolink belegt, nichts geschrieben. Bitte erneut versuchen.") from err
        except VitocalApiAuthError as err:
            self.coordinator.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(f"{self.name}: Token abgelehnt") from err
        except VitocalApiError as err:
            raise HomeAssistantError(f"{self.name}: Schreiben fehlgeschlagen ({err})") from err
        _LOGGER.info(
            "%s: %s -> %s (changed: %s)", self.spec.key, result.get("previous"), result.get("value"), result.get("changed")
        )
        self.coordinator.set_value(self.spec.key, result.get("value"))
