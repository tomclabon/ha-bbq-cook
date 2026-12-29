"""Meat cook start: set automatically on Prepping -> Cooking, editable if you forgot."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.util import dt as dt_util

from .entity import CookEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c = entry.runtime_data
    async_add_entities(MeatCookStart(c, i) for i in range(c.meat_count))


class MeatCookStart(CookEntity, DateTimeEntity):
    _attr_translation_key = "meat_cook_start"

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, f"meat_{index + 1}_cook_start", number=index + 1)
        self.index = index

    @property
    def native_value(self) -> datetime | None:
        start = self.settings.meats[self.index].cook_start
        return None if start is None else dt_util.utc_from_timestamp(start)

    async def async_set_value(self, value: datetime) -> None:
        self.coordinator.async_update_settings(
            lambda s: setattr(s.meats[self.index], "cook_start", value.timestamp())
        )
