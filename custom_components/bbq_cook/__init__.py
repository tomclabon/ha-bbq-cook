"""BBQ Cook: turns probe temperature sensors into a cook (pit, meats, ETAs, alerts).

Home Assistant imports live inside functions so the HA-free core (and its tests)
can be imported without Home Assistant installed.
"""
from __future__ import annotations

PLATFORMS = ["binary_sensor", "datetime", "number", "select", "sensor", "switch", "text"]


async def async_setup(hass, config) -> bool:
    from .services import async_register_services

    async_register_services(hass)
    return True


async def async_setup_entry(hass, entry) -> bool:
    from .coordinator import CookCoordinator

    coordinator = CookCoordinator(hass, entry)
    await coordinator.async_load()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_start()
    await coordinator.async_apply_display_unit()
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass, entry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_stop()
    return ok
