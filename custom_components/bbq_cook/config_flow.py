"""Config flow: name the cook, pick the probe sensors, choose how many meat slots."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import CONF_MEAT_SLOTS, CONF_PROBES, DEFAULT_MEAT_SLOTS, DOMAIN, MAX_MEAT_SLOTS


def _probe_schema(defaults: dict[str, Any]) -> dict:
    return {
        vol.Required(CONF_PROBES, default=defaults.get(CONF_PROBES, [])): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="temperature", multiple=True)
        ),
        vol.Required(CONF_MEAT_SLOTS, default=defaults.get(CONF_MEAT_SLOTS, DEFAULT_MEAT_SLOTS)): selector.NumberSelector(
            selector.NumberSelectorConfig(min=1, max=MAX_MEAT_SLOTS, step=1, mode=selector.NumberSelectorMode.BOX)
        ),
    }


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    return {**user_input, CONF_MEAT_SLOTS: int(user_input[CONF_MEAT_SLOTS])}


class CookConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            if not user_input[CONF_PROBES]:
                errors[CONF_PROBES] = "no_probes"
            else:
                data = _clean(user_input)
                return self.async_create_entry(title=data.pop(CONF_NAME), data=data)
        schema = vol.Schema({vol.Required(CONF_NAME, default="Cook"): str, **_probe_schema(user_input or {})})
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return CookOptionsFlow()


class CookOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            if not user_input[CONF_PROBES]:
                errors[CONF_PROBES] = "no_probes"
            else:
                return self.async_create_entry(data=_clean(user_input))
        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(step_id="init", data_schema=vol.Schema(_probe_schema(current)), errors=errors)
