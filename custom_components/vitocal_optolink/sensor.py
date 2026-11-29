"""Read-only values of the heat pump."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VitocalConfigEntry
from .discovery import EntitySpec
from .entity import VitocalEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: VitocalConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(
        VitocalSensor(entry, spec) for spec in entry.runtime_data.specs if spec.platform == Platform.SENSOR
    )


class VitocalSensor(VitocalEntity, SensorEntity):

    def __init__(self, entry: VitocalConfigEntry, spec: EntitySpec) -> None:
        super().__init__(entry, spec)
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_device_class = spec.device_class
        self._attr_state_class = spec.state_class
        self._attr_suggested_display_precision = spec.precision
        if spec.options is not None:
            self._attr_options = spec.options
            self._attr_translation_key = spec.key.lower()

    @property
    def native_value(self) -> Any:
        raw = self.raw
        if self.spec.device_class == SensorDeviceClass.ENUM:
            # options are the API values in lower case (translation keys); unknown codes such as
            # UNKNOWN_0x03 from the API become None
            state = str(raw).lower() if raw is not None else None
            return state if state in (self.spec.options or []) else None
        return raw

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        entry = self.entry_data or {}
        if "week" in entry:
            return {"week": entry["week"], "week_start": entry.get("week_start")}
        return None
