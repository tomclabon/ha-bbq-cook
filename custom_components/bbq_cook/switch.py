"""Master switch for cook alerts."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity

from .entity import CookEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([Notifications(entry.runtime_data)])


class Notifications(CookEntity, SwitchEntity):
    _attr_translation_key = "notifications"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "notifications")

    @property
    def is_on(self) -> bool:
        return self.settings.notifications

    async def async_turn_on(self, **kwargs) -> None:
        self.coordinator.async_update_settings(lambda s: setattr(s, "notifications", True))

    async def async_turn_off(self, **kwargs) -> None:
        self.coordinator.async_update_settings(lambda s: setattr(s, "notifications", False))
