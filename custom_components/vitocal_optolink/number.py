"""Writable setpoints: only commands with access_mode RW, a numeric type and min/max limits.

Writing goes through PUT /command/<name>. The API reads first, writes only if the value differs
and reads back; the value read back becomes the new state immediately.
"""

from __future__ import annotations

import logging

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import VitocalApiAuthError, VitocalApiBusy, VitocalApiError, VitocalApiValueError, VitocalApiVerifyError
from .coordinator import VitocalConfigEntry
from .discovery import EntitySpec
from .entity import VitocalEntity

_LOGGER = logging.getLogger(__name__)

# one write at a time
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: VitocalConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(
        VitocalNumber(entry, spec) for spec in entry.runtime_data.specs if spec.platform == Platform.NUMBER
    )


class VitocalNumber(VitocalEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, entry: VitocalConfigEntry, spec: EntitySpec) -> None:
        super().__init__(entry, spec)
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_device_class = spec.device_class
        self._attr_native_min_value = spec.min_value
        self._attr_native_max_value = spec.max_value
        self._attr_native_step = spec.step

    @property
    def native_value(self) -> float | None:
        return self.raw

    async def async_set_native_value(self, value: float) -> None:
        # the heating stores one decimal; send a plain number, integers without fraction
        send = int(value) if float(value).is_integer() else round(value, 1)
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
