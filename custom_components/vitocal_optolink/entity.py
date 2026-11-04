"""Base entity: one value of /commands/all."""

from __future__ import annotations

from typing import Any

from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import VitocalConfigEntry, VitocalCoordinator
from .discovery import EntitySpec


def device_info(entry: VitocalConfigEntry) -> DeviceInfo:
    info = entry.runtime_data.info.get("device", {})
    software = info.get("software_index")
    return DeviceInfo(
        identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
        manufacturer="Viessmann",
        name=entry.title,
        model="Vitotronic 200 WO1C" if info.get("data_point_list", "").startswith("CU401B") else None,
        model_id=info.get("data_point_list"),
        hw_version=str(info["hardware_index"]) if "hardware_index" in info else None,
        sw_version=f"{software} ({info.get('developer_version')})" if software is not None else None,
        configuration_url=entry.runtime_data.coordinator.client.base_url + "info",
    )


class VitocalEntity(CoordinatorEntity[VitocalCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, entry: VitocalConfigEntry, spec: EntitySpec) -> None:
        super().__init__(entry.runtime_data.coordinator)
        self.spec = spec
        self._attr_unique_id = f"{entry.unique_id or entry.entry_id}_{spec.key}"
        self._attr_name = spec.name
        self._attr_device_info = device_info(entry)
        self._attr_icon = spec.icon
        self._attr_entity_registry_enabled_default = spec.enabled
        if spec.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def entry_data(self) -> dict[str, Any] | None:
        data = self.coordinator.data or {}
        return data.get(self.spec.key)

    @property
    def available(self) -> bool:
        entry = self.entry_data
        return super().available and entry is not None and "error" not in entry

    @property
    def raw(self) -> Any:
        entry = self.entry_data
        return entry.get("raw") if entry else None
