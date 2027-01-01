"""Setup of a device."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import NanoleafAuthError, NanoleafClient, NanoleafError
from .const import CONF_EUI64, DEFAULT_PORT, DOMAIN


def _manual_schema(data: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=data.get(CONF_HOST, vol.UNDEFINED)): str,
            vol.Required(CONF_PORT, default=data.get(CONF_PORT, DEFAULT_PORT)): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=65535)
            ),
            vol.Optional(CONF_TOKEN): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )


class HALeafConfigFlow(ConfigFlow, domain=DOMAIN):
    """Adds a device."""

    VERSION = 2

    def __init__(self) -> None:
        """Initialize the flow."""
        self._found: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start a setup by hand."""
        return await self.async_step_manual()

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a device found on the network."""
        host = discovery_info.host
        eui64 = discovery_info.properties.get("eui64") or discovery_info.name
        await self.async_set_unique_id(eui64)
        self._abort_if_unique_id_configured()
        for entry in self._async_current_entries(include_ignore=False):
            known = entry.data.get(CONF_EUI64)
            if known != eui64 and (known or entry.data[CONF_HOST] != host):
                continue
            moved = entry.data[CONF_HOST] != host
            self.hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_HOST: host, CONF_EUI64: eui64}
            )
            if moved:
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
            return self.async_abort(reason="already_configured")

        self._found = {
            CONF_HOST: host,
            CONF_PORT: discovery_info.port or DEFAULT_PORT,
            CONF_EUI64: eui64,
        }
        name = discovery_info.name.removesuffix(f".{discovery_info.type}")
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_pair()

    async def async_step_pair(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Request a token from the device that was found."""
        errors: dict[str, str] = {}
        if user_input is not None and (
            result := await self._finish(dict(self._found), errors)
        ):
            return result
        return self.async_show_form(
            step_id="pair",
            data_schema=vol.Schema({}),
            description_placeholders={
                "name": self.context["title_placeholders"]["name"],
                "host": self._found[CONF_HOST],
            },
            errors=errors,
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter address and token."""
        errors: dict[str, str] = {}
        if user_input is not None and (
            result := await self._finish(dict(user_input), errors)
        ):
            return result
        return self.async_show_form(
            step_id="manual",
            data_schema=_manual_schema(user_input or self._known_data()),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change address or token."""
        return await self.async_step_manual(user_input)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Ask for a new token."""
        return await self.async_step_manual()

    def _known_data(self) -> Mapping[str, Any]:
        if self.source == SOURCE_REAUTH:
            return self._get_reauth_entry().data
        if self.source == SOURCE_RECONFIGURE:
            return self._get_reconfigure_entry().data
        return {}

    async def _finish(
        self, data: dict[str, Any], errors: dict[str, str]
    ) -> ConfigFlowResult | None:
        """Check the connection and save; without a token, ask for one."""
        data[CONF_HOST] = data[CONF_HOST].strip()
        token = (data.get(CONF_TOKEN) or "").strip()
        client = NanoleafClient(
            async_get_clientsession(self.hass), data[CONF_HOST], data[CONF_PORT], token
        )
        try:
            data[CONF_TOKEN] = token or await client.pair()
            info = await client.info()
        except NanoleafAuthError:
            errors["base"] = "invalid_auth" if token else "not_pairing"
            return None
        except NanoleafError:
            errors["base"] = "cannot_connect"
            return None

        await self.async_set_unique_id(str(info["serialNo"]))
        if self.source in (SOURCE_REAUTH, SOURCE_RECONFIGURE):
            self._abort_if_unique_id_mismatch(reason="wrong_device")
            entry = (
                self._get_reauth_entry()
                if self.source == SOURCE_REAUTH
                else self._get_reconfigure_entry()
            )
            return self.async_update_reload_and_abort(entry, data_updates=data)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=info.get("name") or "Nanoleaf", data=data)
