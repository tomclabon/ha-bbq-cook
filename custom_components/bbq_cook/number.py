"""Settings: meat targets and pit limits, shown in the chosen display unit (stored in C)."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature

from .entity import CookEntity

# (min, max, step) per display unit
MEAT_RANGE = {UnitOfTemperature.FAHRENHEIT: (80, 230, 1), UnitOfTemperature.CELSIUS: (25, 110, 0.5)}
PIT_RANGE = {UnitOfTemperature.FAHRENHEIT: (150, 600, 5), UnitOfTemperature.CELSIUS: (65, 315, 1)}


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c = entry.runtime_data
    entities: list[NumberEntity] = [PitLimit(c, "pit_low_c"), PitLimit(c, "pit_high_c")]
    entities += [MeatTarget(c, i) for i in range(c.meat_count)]
    async_add_entities(entities)


class _TemperatureSetting(CookEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    ranges: dict

    @property
    def native_unit_of_measurement(self) -> str:
        return self.coordinator.unit

    @property
    def native_min_value(self) -> float:
        return self.ranges[self.coordinator.unit][0]

    @property
    def native_max_value(self) -> float:
        return self.ranges[self.coordinator.unit][1]

    @property
    def native_step(self) -> float:
        return self.ranges[self.coordinator.unit][2]

    def _display(self, celsius: float) -> float:
        step = self.native_step
        return round(round(self.coordinator.to_display(celsius) / step) * step, 1)


class MeatTarget(_TemperatureSetting):
    _attr_translation_key = "meat_target"
    ranges = MEAT_RANGE

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, f"meat_{index + 1}_target", number=index + 1)
        self.index = index

    @property
    def native_value(self) -> float:
        return self._display(self.settings.meats[self.index].target_c)

    async def async_set_native_value(self, value: float) -> None:
        celsius = self.coordinator.from_display(value)
        self.coordinator.async_update_settings(lambda s: setattr(s.meats[self.index], "target_c", celsius))


class PitLimit(_TemperatureSetting):
    ranges = PIT_RANGE

    def __init__(self, coordinator, field: str) -> None:
        key = field.removesuffix("_c")
        super().__init__(coordinator, key)
        self.field = field
        self._attr_translation_key = key

    @property
    def native_value(self) -> float:
        return self._display(getattr(self.settings, self.field))

    async def async_set_native_value(self, value: float) -> None:
        celsius = self.coordinator.from_display(value)
        self.coordinator.async_update_settings(lambda s: setattr(s, self.field, celsius))
