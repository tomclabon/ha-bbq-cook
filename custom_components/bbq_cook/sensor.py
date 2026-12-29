"""Computed sensors: pit and meat temperatures, statuses, ETAs, rates, and the alert list."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfTemperature
from homeassistant.util import dt as dt_util

from .entity import CookEntity

PIT_STATUSES = ["no_probes", "warming_up", "low", "ok", "high"]
MEAT_STATUSES = ["no_probes", "prepping", "estimating", "cooking", "stalled", "wont_reach", "cooling", "ready", "resting"]


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c = entry.runtime_data
    entities: list[SensorEntity] = [PitTemperature(c), PitStatus(c), Alerts(c)]
    for i in range(c.meat_count):
        entities += [MeatTemperature(c, i), MeatStatus(c, i), MeatEta(c, i), MeatRate(c, i)]
    async_add_entities(entities)


def _ts(epoch: float | None) -> datetime | None:
    return None if epoch is None else dt_util.utc_from_timestamp(epoch)


class _Temperature(CookEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_unit_of_measurement = UnitOfTemperature.FAHRENHEIT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    @property
    def available(self) -> bool:
        return super().available and self.native_value is not None


class PitTemperature(_Temperature):
    _attr_translation_key = "pit_temperature"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "pit_temperature")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.pit_c

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self.coordinator.data
        return {"probes": list(d.pit_probes), "lid_open": d.lid_open, "cook_start": _ts(d.cook_start)}


class PitStatus(CookEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = PIT_STATUSES
    _attr_translation_key = "pit_status"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "pit_status")

    @property
    def native_value(self) -> str:
        return self.coordinator.data.pit_status


class _Meat(CookEntity):
    def __init__(self, coordinator, index: int, key: str) -> None:
        super().__init__(coordinator, f"meat_{index + 1}_{key}", number=index + 1)
        self.index = index

    @property
    def meat(self):
        return self.coordinator.data.meats[self.index]


class MeatTemperature(_Meat, _Temperature):
    _attr_translation_key = "meat_temperature"

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, index, "temperature")

    @property
    def native_value(self) -> float | None:
        return self.meat.temperature_c

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        m = self.meat
        return {
            "meat_name": m.name,
            "probes": list(m.probes),
            "target": round(self.coordinator.to_display(m.target_c)),
            "stage": m.stage,
            "cook_start": _ts(m.cook_start),
        }


class MeatStatus(_Meat, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = MEAT_STATUSES
    _attr_translation_key = "meat_status"

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, index, "status")

    @property
    def native_value(self) -> str:
        return self.meat.status


class MeatEta(_Meat, SensorEntity):
    """When the meat should reach its target. `forecast` = [[ms, temp], ...] in the display unit, for charts."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_translation_key = "meat_eta"
    _unrecorded_attributes = frozenset({"forecast"})

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, index, "eta")

    @property
    def native_value(self) -> datetime | None:
        return _ts(self.meat.eta)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self.coordinator
        return {"forecast": [[int(t * 1000), round(c.to_display(v), 1)] for t, v in self.meat.forecast]}


class MeatRate(_Meat, SensorEntity):
    _attr_translation_key = "meat_rate"
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator, index: int) -> None:
        super().__init__(coordinator, index, "rate")

    @property
    def native_unit_of_measurement(self) -> str:
        return f"{self.coordinator.unit}/h"

    @property
    def native_value(self) -> float | None:
        rate = self.meat.rate_c_per_h
        return None if rate is None else round(self.coordinator.delta_to_display(rate), 1)


class Alerts(CookEntity, SensorEntity):
    """Number of active alerts; `alerts` lists them for the household notifications framework."""

    _attr_translation_key = "alerts"
    _unrecorded_attributes = frozenset({"alerts"})

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "alerts")

    @property
    def native_value(self) -> int:
        return len(self.coordinator.data.alerts)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self.coordinator
        return {"alerts": [{"key": key, **c.alert_details(key)} for key in c.data.alerts]}
