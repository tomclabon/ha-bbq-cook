"""Base entity: everything hangs off one "Cook" device per config entry."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CookCoordinator


class CookEntity(CoordinatorEntity[CookCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: CookCoordinator, key: str, number: int | None = None) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )
        if number is not None:
            self._attr_translation_placeholders = {"number": str(number)}

    @property
    def settings(self):
        return self.coordinator.engine.settings
