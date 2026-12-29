"""Settings: meat names and probe labels."""
from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.const import EntityCategory

from .entity import CookEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c = entry.runtime_data
    entities: list[TextEntity] = [MeatName(c, i) for i in range(c.meat_count)]
    entities += [ProbeLabel(c, i) for i in range(len(c.sources))]
    async_add_entities(entities)


class MeatName(CookEntity, TextEntity):
    _attr_translation_key = "meat_name"
    _attr_native_max = 40

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, f"meat_{index + 1}_name", number=index + 1)
        self.index = index

    @property
    def native_value(self) -> str:
        return self.settings.meats[self.index].name

    async def async_set_value(self, value: str) -> None:
        self.coordinator.async_update_settings(lambda s: setattr(s.meats[self.index], "name", value.strip()))


class ProbeLabel(CookEntity, TextEntity):
    """Where a probe is, e.g. "left" or "near firebox"; shown when a pit/meat has several probes."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "probe_label"
    _attr_native_max = 20

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, f"probe_{index + 1}_label", number=index + 1)
        self.index = index

    @property
    def native_value(self) -> str:
        return self.settings.labels[self.index]

    async def async_set_value(self, value: str) -> None:
        self.coordinator.async_update_settings(lambda s: s.labels.__setitem__(self.index, value.strip()))
