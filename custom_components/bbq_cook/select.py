"""Settings: probe roles, meat stages, display unit."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory

from .core.engine import STAGES, UNITS
from .entity import CookEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c = entry.runtime_data
    entities: list[SelectEntity] = [TemperatureUnit(c)]
    entities += [ProbeRole(c, i) for i in range(len(c.sources))]
    entities += [MeatStage(c, i) for i in range(c.meat_count)]
    async_add_entities(entities)


class ProbeRole(CookEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "probe_role"

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, f"probe_{index + 1}_role", number=index + 1)
        self.index = index
        self._attr_options = coordinator.engine.settings.role_options()

    @property
    def current_option(self) -> str:
        return self.settings.roles[self.index]

    async def async_select_option(self, option: str) -> None:
        self.coordinator.async_update_settings(lambda s: s.roles.__setitem__(self.index, option))


class MeatStage(CookEntity, SelectEntity):
    _attr_translation_key = "meat_stage"
    _attr_options = list(STAGES)

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, f"meat_{index + 1}_stage", number=index + 1)
        self.index = index

    @property
    def current_option(self) -> str:
        return self.settings.meats[self.index].stage

    async def async_select_option(self, option: str) -> None:
        self.coordinator.async_set_stage(self.index, option)


class TemperatureUnit(CookEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "temperature_unit"
    _attr_options = list(UNITS)

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "temperature_unit")

    @property
    def current_option(self) -> str:
        return self.settings.unit

    async def async_select_option(self, option: str) -> None:
        self.coordinator.async_update_settings(lambda s: setattr(s, "unit", option))
        await self.coordinator.async_apply_display_unit()
