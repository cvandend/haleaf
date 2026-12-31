"""Commands for the dashboard card."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .community import CommunityClient, CommunityError
from .const import (
    CONF_SCENES,
    CONF_SECONDS,
    CONF_SHUFFLE,
    DOMAIN,
    MAX_SECONDS,
    MIN_SECONDS,
)
from .coordinator import HALeafCoordinator, Step

type Message = dict[str, Any]
type Handler = Callable[[HomeAssistant, HALeafCoordinator, Message], Awaitable[Any]]


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    """Register the commands."""
    for command in (search, play, save, save_loop, delete_loop):
        websocket_api.async_register_command(hass, command)


def _coordinator(hass: HomeAssistant, entity_id: str) -> HALeafCoordinator:
    entity = er.async_get(hass).async_get(entity_id)
    entry = (
        hass.config_entries.async_get_entry(entity.config_entry_id)
        if entity and entity.platform == DOMAIN and entity.config_entry_id
        else None
    )
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="cannot_connect"
        )
    return entry.runtime_data


def _device_command(handler: Handler) -> Any:
    """Look up the device and report failures to the card."""

    @wraps(handler)
    async def command(
        hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: Message
    ) -> None:
        try:
            result = await handler(hass, _coordinator(hass, msg["entity_id"]), msg)
        except CommunityError:
            connection.send_error(
                msg["id"], "community", "Community scenes not reachable"
            )
        except HomeAssistantError as err:
            connection.send_error(msg["id"], "failed", str(err))
        else:
            connection.send_result(msg["id"], result)

    return websocket_api.async_response(command)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "haleaf/community/search",
        vol.Required("entity_id"): cv.entity_id,
        vol.Optional("query", default=""): vol.All(str, vol.Length(max=100)),
        vol.Optional("page", default=1): vol.All(int, vol.Range(min=1, max=500)),
    }
)
@_device_command
async def search(
    hass: HomeAssistant, coordinator: HALeafCoordinator, msg: Message
) -> Any:
    """Search the community scenes."""
    client = CommunityClient(async_get_clientsession(hass))
    return await client.search(msg["query"].strip(), msg["page"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "haleaf/community/play",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("key"): str,
        vol.Required("name"): vol.All(str, vol.Length(min=1, max=32)),
    }
)
@_device_command
async def play(
    hass: HomeAssistant, coordinator: HALeafCoordinator, msg: Message
) -> None:
    """Play a scene from the community without storing it."""
    client = CommunityClient(async_get_clientsession(hass))
    await coordinator.async_preview(await client.download(msg["key"], msg["name"]))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "haleaf/community/save",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("key"): str,
        vol.Required("name"): vol.All(str, vol.Length(min=1, max=32)),
    }
)
@websocket_api.require_admin
@_device_command
async def save(
    hass: HomeAssistant, coordinator: HALeafCoordinator, msg: Message
) -> Any:
    """Store a scene from the community on the lights."""
    client = CommunityClient(async_get_clientsession(hass))
    scene = await client.download(msg["key"], msg["name"])
    return {"name": await coordinator.async_save(scene)}


@websocket_api.websocket_command(
    {
        vol.Required("type"): "haleaf/loop/save",
        vol.Required("entity_id"): cv.entity_id,
        vol.Optional("loop_id"): str,
        vol.Required("name"): vol.All(str, vol.Strip, vol.Length(min=1, max=50)),
        vol.Required(CONF_SCENES): vol.All(
            [{vol.Required("name"): str, vol.Optional("key"): vol.Any(str, None)}],
            vol.Length(min=1, max=50),
        ),
        vol.Required(CONF_SECONDS): vol.All(
            int, vol.Range(min=MIN_SECONDS, max=MAX_SECONDS)
        ),
        vol.Required(CONF_SHUFFLE): bool,
    }
)
@websocket_api.require_admin
@_device_command
async def save_loop(
    hass: HomeAssistant, coordinator: HALeafCoordinator, msg: Message
) -> None:
    """Create or change a loop."""
    loop_id = msg.get("loop_id")
    if loop_id is not None and loop_id not in coordinator.config_entry.subentries:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="unknown_loop",
            translation_placeholders={"loop": msg["name"]},
        )
    if not coordinator.check_loop_name(msg["name"], loop_id):
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="name_in_use"
        )
    # Community scenes that are already in a loop are not downloaded again.
    known = {
        step.key: step
        for loop in coordinator.loops.values()
        for step in loop.scenes
        if step.key
    }
    client = CommunityClient(async_get_clientsession(hass))
    steps = []
    for item in msg[CONF_SCENES]:
        if not (key := item.get("key")):
            steps.append(Step(item["name"]))
            continue
        if key not in known:
            scene = await client.download(key, item["name"])
            known[key] = Step(scene.name, key, scene)
        steps.append(known[key])
    coordinator.async_save_loop(
        loop_id,
        msg["name"],
        {
            CONF_SCENES: [step.as_dict() for step in steps],
            CONF_SECONDS: msg[CONF_SECONDS],
            CONF_SHUFFLE: msg[CONF_SHUFFLE],
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "haleaf/loop/delete",
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("loop_id"): str,
    }
)
@websocket_api.require_admin
@_device_command
async def delete_loop(
    hass: HomeAssistant, coordinator: HALeafCoordinator, msg: Message
) -> None:
    """Delete a loop."""
    if msg["loop_id"] in coordinator.config_entry.subentries:
        hass.config_entries.async_remove_subentry(
            coordinator.config_entry, msg["loop_id"]
        )
