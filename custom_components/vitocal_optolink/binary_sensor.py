"""On/off states of the heat pump, e.g. heating rod stages."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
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
        VitocalBinarySensor(entry, spec)
        for spec in entry.runtime_data.specs
        if spec.platform == Platform.BINARY_SENSOR
    )


class VitocalBinarySensor(VitocalEntity, BinarySensorEntity):

    def __init__(self, entry: VitocalConfigEntry, spec: EntitySpec) -> None:
        super().__init__(entry, spec)
        self._attr_device_class = spec.device_class

    @property
    def is_on(self) -> bool | None:
        raw = self.raw
        if raw is None:
            return None
        # relay states: 0 = off, 1 = on (2 would mean "not present", not configured as binary)
        return raw == 1
