"""Config flow: address of the pyvcontrol API and optional token."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import create_client
from .api import VitocalApiAuthError, VitocalApiBusy, VitocalApiError
from .const import (
    CONF_BASE_PATH,
    CONF_SCAN_INTERVAL,
    CONF_TOKEN,
    CONF_WRITE_DELAY,
    DEFAULT_BASE_PATH,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_WRITE_DELAY,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MAX_WRITE_DELAY,
    MIN_SCAN_INTERVAL,
)
from .coordinator import VitocalConfigEntry

_LOGGER = logging.getLogger(__name__)

TOKEN_SELECTOR = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))


def _connection_schema(defaults: Mapping[str, Any]) -> dict:
    return {
        vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, vol.UNDEFINED)): str,
        vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Required(CONF_BASE_PATH, default=defaults.get(CONF_BASE_PATH, DEFAULT_BASE_PATH)): str,
        vol.Optional(CONF_TOKEN, description={"suggested_value": defaults.get(CONF_TOKEN)}): TOKEN_SELECTOR,
    }


class VitocalConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _validate(self, data: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str]]:
        """Reads /info. Returns (info, errors)."""
        try:
            info = await create_client(self.hass, data).info()
        except VitocalApiAuthError:
            return None, {"base": "invalid_auth"}
        except VitocalApiBusy:
            return None, {"base": "busy"}
        except VitocalApiError as err:
            _LOGGER.debug("Connection test failed: %s", err)
            return None, {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected error during connection test")
            return None, {"base": "unknown"}
        if not isinstance(info, dict) or "raw" not in info.get("device", {}):
            return None, {"base": "not_pyvcontrol"}
        return info, {}

    @staticmethod
    def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
        data = {k: v for k, v in user_input.items() if k != CONF_NAME}
        if not data.get(CONF_TOKEN):
            data.pop(CONF_TOKEN, None)
        return data

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = self._clean(user_input)
            info, errors = await self._validate(data)
            if info:
                # device identification of the heat pump; one API serves one heat pump
                await self.async_set_unique_id(info["device"]["raw"])
                self._abort_if_unique_id_configured(updates=data)
                return self.async_create_entry(title=user_input.get(CONF_NAME) or DEFAULT_NAME, data=data)
        defaults = user_input or {}
        schema = {
            vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, DEFAULT_NAME)): str,
            **_connection_schema(defaults),
        }
        return self.async_show_form(step_id="user", data_schema=vol.Schema(schema), errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = self._clean({**entry.data, CONF_TOKEN: user_input.get(CONF_TOKEN)})
            info, errors = await self._validate(data)
            if info:
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Optional(CONF_TOKEN): TOKEN_SELECTOR}),
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = self._clean(user_input)
            info, errors = await self._validate(data)
            if info:
                await self.async_set_unique_id(info["device"]["raw"])
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data=data)
        defaults = user_input or entry.data
        return self.async_show_form(
            step_id="reconfigure", data_schema=vol.Schema(_connection_schema(defaults)), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: VitocalConfigEntry) -> OptionsFlow:
        return VitocalOptionsFlow()


class VitocalOptionsFlow(OptionsFlow):

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data={
                CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                CONF_WRITE_DELAY: int(user_input[CONF_WRITE_DELAY]),
            })
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL, default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_WRITE_DELAY, default=options.get(CONF_WRITE_DELAY, DEFAULT_WRITE_DELAY)
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=MAX_WRITE_DELAY,
                        step=1,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
