"""HALeaf: scenes and scene loops for Nanoleaf Matter WiFi lights."""

from __future__ import annotations

import asyncio
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.lovelace.const import LOVELACE_DATA, MODE_STORAGE
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .api import NanoleafAuthError, NanoleafClient, NanoleafError
from .const import CONF_NANOLEAF_ENTRY, DEFAULT_PORT, DOMAIN, FRONTEND_URL
from .coordinator import HALeafConfigEntry, HALeafCoordinator
from .websocket import async_register_commands

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARD_URL = f"{FRONTEND_URL}/haleaf-card.js"
_CARD_LOCK = asyncio.Lock()
PLATFORMS = [Platform.BUTTON, Platform.LIGHT, Platform.SELECT]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the card file and register its commands."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_URL, str(Path(__file__).parent / "frontend"), False)]
    )
    async_register_commands(hass)
    return True


async def _async_load_card(hass: HomeAssistant) -> None:
    """Register the card as a dashboard resource.

    Clients can hold a cached start page, so a script listed only there (extra
    JS) can be missing. Resources are requested when a dashboard opens.
    """
    integration = await async_get_integration(hass, DOMAIN)
    url = f"{CARD_URL}?v={integration.version}"
    lovelace = hass.data[LOVELACE_DATA]
    if lovelace.resource_mode != MODE_STORAGE:
        add_extra_js_url(hass, url)
        return
    async with _CARD_LOCK:  # devices are set up in parallel
        await lovelace.resources.async_get_info()  # loads the collection
        ours = _card_resources(hass)
        if not ours:
            await lovelace.resources.async_create_item(
                {"res_type": "module", "url": url}
            )
        elif ours[0]["url"] != url:
            await lovelace.resources.async_update_item(ours[0]["id"], {"url": url})


def _card_resources(hass: HomeAssistant) -> list[dict]:
    """Return the dashboard resources that hold the card."""
    return [
        item
        for item in hass.data[LOVELACE_DATA].resources.async_items()
        if item["url"].split("?")[0] == CARD_URL
    ]


async def async_remove_entry(hass: HomeAssistant, entry: HALeafConfigEntry) -> None:
    """Remove the card with the last device."""
    lovelace = hass.data.get(LOVELACE_DATA)
    if (
        lovelace is None
        or lovelace.resource_mode != MODE_STORAGE
        or hass.config_entries.async_entries(DOMAIN)
    ):
        return
    for item in _card_resources(hass):
        await lovelace.resources.async_delete_item(item["id"])


def _follow_nanoleaf_entry(hass: HomeAssistant, entry: HALeafConfigEntry) -> None:
    """Take over a new address or token from the Nanoleaf integration."""
    source = hass.config_entries.async_get_entry(
        entry.data.get(CONF_NANOLEAF_ENTRY, "")
    )
    if source and source.data.get(CONF_HOST) and source.data.get(CONF_TOKEN):
        hass.config_entries.async_update_entry(
            entry,
            data={
                **entry.data,
                CONF_HOST: source.data[CONF_HOST],
                CONF_TOKEN: source.data[CONF_TOKEN],
            },
        )


async def async_setup_entry(hass: HomeAssistant, entry: HALeafConfigEntry) -> bool:
    """Set up one device."""
    await _async_load_card(hass)
    _follow_nanoleaf_entry(hass, entry)
    client = NanoleafClient(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data.get(CONF_PORT, DEFAULT_PORT),
        entry.data[CONF_TOKEN],
    )
    try:
        info = await client.info()
    except NanoleafAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except NanoleafError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="cannot_connect"
        ) from err

    coordinator = HALeafCoordinator(hass, entry, client, info)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    return True


async def _async_entry_updated(hass: HomeAssistant, entry: HALeafConfigEntry) -> None:
    entry.runtime_data.async_loops_changed()


async def async_unload_entry(hass: HomeAssistant, entry: HALeafConfigEntry) -> bool:
    """Unload one device."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
