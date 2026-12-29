"""Alert binary sensors (on = needs attention now) and cook-in-progress."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.util import dt as dt_util

from .entity import CookEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        CookInProgress(c),
        AlertSensor(c, "pit_low"),
        AlertSensor(c, "pit_high"),
        AlertSensor(c, "probes_lost"),
    ]
    entities += [AlertSensor(c, f"meat_{i + 1}_ready", number=i + 1) for i in range(c.meat_count)]
    async_add_entities(entities)


class CookInProgress(CookEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_translation_key = "cook_in_progress"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "cook_in_progress")

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.cook_in_progress

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        start = self.coordinator.data.cook_start
        return {"cook_start": None if start is None else dt_util.utc_from_timestamp(start)}


class AlertSensor(CookEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator, key: str, number: int | None = None) -> None:
        super().__init__(coordinator, f"alert_{key}", number=number)
        self.key = key
        self._attr_translation_key = "alert_meat_ready" if key.startswith("meat_") else f"alert_{key}"

    @property
    def is_on(self) -> bool:
        return self.key in self.coordinator.data.alerts

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self.coordinator.alert_details(self.key) if self.is_on else None
