"""bbq_cook.acknowledge: acknowledge or snooze a cook alert, from anywhere."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, SERVICE_ACKNOWLEDGE

SCHEMA = vol.Schema(
    {
        vol.Required("alert"): cv.string,
        vol.Optional("snooze_minutes", default=0): vol.All(vol.Coerce(float), vol.Range(min=0, max=1440)),
    }
)


@callback
def async_register_services(hass: HomeAssistant) -> None:
    async def acknowledge(call: ServiceCall) -> None:
        handled = False
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                handled |= entry.runtime_data.async_acknowledge(call.data["alert"], call.data["snooze_minutes"])
        if not handled:
            raise ServiceValidationError(f"Unknown cook alert: {call.data['alert']}")

    hass.services.async_register(DOMAIN, SERVICE_ACKNOWLEDGE, acknowledge, schema=SCHEMA)
