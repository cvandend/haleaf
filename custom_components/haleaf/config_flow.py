"""Setup of a device."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import NanoleafAuthError, NanoleafClient, NanoleafError
from .const import (
    CONF_NANOLEAF_ENTRY,
    DEFAULT_PORT,
    DOMAIN,
    NANOLEAF_DOMAIN,
)

CONF_DEVICE = "device"
MANUAL = "manual"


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

    VERSION = 1

    def _candidates(self) -> dict[str, ConfigEntry]:
        """Return devices of the Nanoleaf integration that are not added yet."""
        used = {
            entry.data.get(CONF_NANOLEAF_ENTRY)
            for entry in self._async_current_entries(include_ignore=False)
        }
        return {
            entry.entry_id: entry
            for entry in self.hass.config_entries.async_entries(NANOLEAF_DOMAIN)
            if entry.entry_id not in used
            and entry.data.get(CONF_HOST)
            and entry.data.get(CONF_TOKEN)
        }

    def _added(self) -> list[str]:
        """Return the devices that came from the Nanoleaf integration."""
        return [
            entry.title
            for entry in self._async_current_entries(include_ignore=False)
            if entry.data.get(CONF_NANOLEAF_ENTRY)
        ]

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a device of the Nanoleaf integration."""
        candidates = self._candidates()
        if not candidates:
            if self._added():
                return await self.async_step_added()
            return await self.async_step_manual()
        errors: dict[str, str] = {}
        if user_input:
            if user_input[CONF_DEVICE] == MANUAL:
                return await self.async_step_manual()
            if source := candidates.get(user_input[CONF_DEVICE]):
                data = {
                    CONF_HOST: source.data[CONF_HOST],
                    CONF_PORT: DEFAULT_PORT,
                    CONF_TOKEN: source.data[CONF_TOKEN],
                    CONF_NANOLEAF_ENTRY: source.entry_id,
                }
                if result := await self._finish(data, errors):
                    return result
        options = [
            SelectOptionDict(
                value=key, label=f"{entry.title} ({entry.data[CONF_HOST]})"
            )
            for key, entry in candidates.items()
        ]
        options.append(SelectOptionDict(value=MANUAL, label=MANUAL))
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE, default=next(iter(candidates))): (
                        SelectSelector(
                            SelectSelectorConfig(
                                options=options, translation_key="device"
                            )
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_added(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Say that nothing is left to take over from the Nanoleaf integration."""
        return self.async_show_menu(
            step_id="added",
            menu_options=["manual"],
            description_placeholders={"devices": ", ".join(self._added())},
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
            return self.async_update_reload_and_abort(entry, data=data)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=info.get("name") or "Nanoleaf", data=data)
