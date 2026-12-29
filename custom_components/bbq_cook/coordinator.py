"""Owns the cook engine: feeds it probe readings, persists settings, publishes snapshots."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import timedelta

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfTemperature
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_MEAT_SLOTS, CONF_PROBES, DEFAULT_MEAT_SLOTS, DOMAIN, TICK_SECONDS
from .core.engine import CookEngine, Settings, Snapshot

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1
_TEMP_UNITS = {u.value for u in UnitOfTemperature}


class CookCoordinator(DataUpdateCoordinator[Snapshot]):
    def __init__(self, hass: HomeAssistant, entry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN)
        options = {**entry.data, **entry.options}
        self.sources: list[str] = list(options[CONF_PROBES])
        self.meat_count = int(options.get(CONF_MEAT_SLOTS, DEFAULT_MEAT_SLOTS))
        self._store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._unsubs: list[CALLBACK_TYPE] = []
        self._pending: CALLBACK_TYPE | None = None
        self.engine: CookEngine

    # ---- lifecycle -------------------------------------------------------------------

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        self.engine = CookEngine(Settings.from_dict(stored, len(self.sources), self.meat_count))
        self.data = self.engine.step(time.time(), self._readings(), fresh=False)

    @callback
    def async_start(self) -> None:
        self._unsubs.append(async_track_state_change_event(self.hass, self.sources, self._on_source))
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_tick, timedelta(seconds=TICK_SECONDS))
        )

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._pending:
            self._pending()
            self._pending = None
        await self._store.async_save(self.engine.settings.to_dict())

    # ---- inputs ----------------------------------------------------------------------

    def _readings(self) -> list[float | None]:
        readings: list[float | None] = []
        for entity_id in self.sources:
            state = self.hass.states.get(entity_id)
            value = None
            if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                try:
                    value = float(state.state)
                except ValueError:
                    value = None
                unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
                if value is not None and unit in _TEMP_UNITS and unit != UnitOfTemperature.CELSIUS:
                    value = TemperatureConverter.convert(value, unit, UnitOfTemperature.CELSIUS)
            readings.append(value)
        return readings

    @callback
    def _on_source(self, _event: Event) -> None:
        # A thermometer updates all its probes at once: coalesce them into one reading.
        if self._pending is None:
            self._pending = async_call_later(self.hass, 1, self._on_settled)

    @callback
    def _on_settled(self, _now) -> None:
        self._pending = None
        self._recompute(fresh=True)

    @callback
    def _on_tick(self, _now) -> None:
        self._recompute(fresh=False)

    @callback
    def _recompute(self, fresh: bool) -> None:
        self.async_set_updated_data(self.engine.step(time.time(), self._readings(), fresh=fresh))
        self._store.async_delay_save(self.engine.settings.to_dict, 10)

    # ---- commands from entities and services ------------------------------------------

    @callback
    def async_update_settings(self, change: Callable[[Settings], None]) -> None:
        change(self.engine.settings)
        self._recompute(fresh=False)

    @callback
    def async_set_stage(self, index: int, stage: str) -> None:
        self.engine.set_stage(index, stage, time.time())
        self._recompute(fresh=False)

    @callback
    def async_acknowledge(self, key: str, snooze_minutes: float = 0) -> bool:
        ok = self.engine.acknowledge(key, time.time(), snooze_minutes * 60)
        self._recompute(fresh=False)
        return ok

    # ---- display units ----------------------------------------------------------------
    # All maths is in C. The display unit only affects what HA shows: sensors get HA's
    # per-entity display unit; numbers, rates, messages and forecasts are converted here.

    @property
    def unit(self) -> str:
        return UnitOfTemperature.FAHRENHEIT if self.engine.settings.unit == "fahrenheit" else UnitOfTemperature.CELSIUS

    def to_display(self, celsius: float) -> float:
        return TemperatureConverter.convert(celsius, UnitOfTemperature.CELSIUS, self.unit)

    def from_display(self, value: float) -> float:
        return TemperatureConverter.convert(value, self.unit, UnitOfTemperature.CELSIUS)

    def delta_to_display(self, celsius: float) -> float:
        return celsius * 1.8 if self.unit == UnitOfTemperature.FAHRENHEIT else celsius

    def fmt(self, celsius: float) -> str:
        return f"{round(self.to_display(celsius))} {self.unit}"

    async def async_apply_display_unit(self) -> None:
        """Set HA's display unit on our temperature sensors and on the source probes."""
        registry = er.async_get(self.hass)
        own = [
            e.entity_id
            for e in er.async_entries_for_config_entry(registry, self.config_entry.entry_id)
            if e.domain == "sensor" and e.unique_id.endswith("_temperature")
        ]
        for entity_id in own + self.sources:
            entry = registry.async_get(entity_id)
            if entry is None:
                continue
            options = dict(entry.options.get("sensor", {}))
            if options.get("unit_of_measurement") == self.unit:
                continue
            options["unit_of_measurement"] = self.unit
            registry.async_update_entity_options(entity_id, "sensor", options)

    # ---- alert presentation (consumed by the household notifications framework) --------

    def alert_details(self, key: str) -> dict[str, str]:
        s = self.engine.settings
        if key == "pit_low":
            return {"title": "Pit too low", "message": f"Below {self.fmt(s.pit_low_c)}", "ack_title": "OK"}
        if key == "pit_high":
            return {"title": "Pit too high", "message": f"Above {self.fmt(s.pit_high_c)}", "ack_title": "OK"}
        if key == "probes_lost":
            return {"title": "No probe readings", "message": "The thermometer has stopped reporting", "ack_title": "OK"}
        index = int(key.split("_")[1]) - 1
        meat = self.data.meats[index]
        return {"title": f"{meat.name} ready", "message": f"Reached {self.fmt(meat.target_c)}", "ack_title": "Resting"}
