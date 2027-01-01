"""Setup, scenes and loops."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from ipaddress import ip_address
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import State as HAState
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

from custom_components.haleaf.api import (
    RANDOM_PLUGIN,
    NanoleafAuthError,
    NanoleafError,
    Scene,
    variants,
)

SCENE = "select.strings_scenes_scene"
LOOP = "select.strings_scenes_loop"
LIGHT = "light.strings_scenes"
COMMUNITY = Scene("Fire", "not-on-device", False, ("FF3700",))


async def pick(hass, entity, option):
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": entity, "option": option},
        blocking=True,
    )
    await hass.async_block_till_done()


async def forward(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


async def command(client, kind, **data):
    await client.send_json_auto_id(
        {"type": f"haleaf/{kind}", "entity_id": SCENE, **data}
    )
    return await client.receive_json()


async def add_loop(hass, ws, name="Mix", scenes=("B", "C"), seconds=60, **extra):
    client = await ws(hass)
    with patch(
        "custom_components.haleaf.websocket.CommunityClient.download",
        return_value=COMMUNITY,
    ) as download:
        reply = await command(
            client,
            "loop/save",
            name=name,
            scenes=[s if isinstance(s, dict) else {"name": s} for s in scenes],
            seconds=seconds,
            shuffle=False,
            **extra,
        )
    await hass.async_block_till_done()
    return reply, download


async def test_entities(hass, entry):
    assert hass.states.get(SCENE).state == "A"
    assert hass.states.get(SCENE).attributes["scenes"][0]["palette"] == ["FF0000"]
    assert hass.states.get(LOOP).state == "off"
    assert hass.states.get(LIGHT).attributes["brightness"] == 51


async def test_card_resource(hass, entry):
    resources = hass.data["lovelace"].resources

    def cards():
        return [i for i in resources.async_items() if "/haleaf-card.js" in i["url"]]

    (card,) = cards()
    assert card["type"] == "module"
    url = card["url"]

    # An older version is updated in place, not added twice.
    await resources.async_update_item(card["id"], {"url": url.split("?")[0] + "?v=0"})
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert cards() == [card]

    # Other cards stay when the last device goes.
    await resources.async_create_item({"res_type": "module", "url": "/local/x.js"})
    await hass.config_entries.async_remove(entry.entry_id)
    assert [i["url"] for i in resources.async_items()] == ["/local/x.js"]


async def test_pick_scene_turns_on(hass, entry, device):
    device.now = replace(device.now, on=False)
    await entry.runtime_data.async_refresh()
    await pick(hass, SCENE, "B")
    assert device.log == [("select", "B"), ("state", {"on": True})]
    assert hass.states.get(LIGHT).state == "on"


async def test_light(hass, entry, device):
    async def on(**data):
        await hass.services.async_call(
            "light", "turn_on", {"entity_id": LIGHT, **data}, blocking=True
        )

    await on(brightness_pct=50)
    assert device.now.brightness == 50
    await on(effect="C")
    assert hass.states.get(SCENE).state == "C"
    await on(hs_color=[120, 100])
    assert hass.states.get(SCENE).state == "unknown"
    assert hass.states.get(SCENE).attributes["playing"] is None


async def test_loop_runs_mixed_scenes(hass, entry, device, hass_ws_client, freezer):
    reply, download = await add_loop(
        hass, hass_ws_client, scenes=["B", {"name": "Fire", "key": "k"}]
    )
    assert reply["success"], reply
    download.assert_called_once()
    await pick(hass, LOOP, "Mix")
    assert hass.states.get(SCENE).state == "B"
    await forward(hass, freezer, 61)
    # The unknown motion is replaced by one the device has.
    assert device.log[-1] == ("display", "Fire")
    assert hass.states.get(SCENE).attributes["playing"] == "Fire"
    for _ in range(3):
        await forward(hass, freezer, 16)
    assert hass.states.get(LOOP).state == "Mix"
    await forward(hass, freezer, 16)
    assert hass.states.get(SCENE).state == "B"


async def test_loop_stops_when_scene_is_picked(
    hass, entry, device, hass_ws_client, freezer
):
    await add_loop(hass, hass_ws_client)
    await pick(hass, LOOP, "Mix")
    await pick(hass, SCENE, "A")
    assert hass.states.get(LOOP).state == "off"
    # The same from the Nanoleaf app.
    await pick(hass, LOOP, "Mix")
    device.now = replace(device.now, selected="A")
    await forward(hass, freezer, 16)
    assert hass.states.get(LOOP).state == "off"
    await forward(hass, freezer, 120)
    assert hass.states.get(SCENE).state == "A"


async def test_loop_survives_poll_during_scene_change(
    hass, entry, device, hass_ws_client
):
    await add_loop(hass, hass_ws_client)
    await pick(hass, LOOP, "Mix")
    coordinator = entry.runtime_data
    reading, answer = asyncio.Event(), asyncio.Event()

    async def slow_state():
        state = device.now
        reading.set()
        await answer.wait()
        return state

    with patch.object(device, "state", slow_state):
        poll = asyncio.create_task(coordinator.async_refresh())
        await reading.wait()
        change = asyncio.create_task(coordinator.async_next())
        await asyncio.sleep(0)
        answer.set()
        await asyncio.gather(poll, change)
    await hass.async_block_till_done()
    assert hass.states.get(LOOP).state == "Mix"
    assert hass.states.get(SCENE).state == "C"


@pytest.mark.parametrize("applied", [True, False])
async def test_loop_survives_lost_answer(hass, entry, device, hass_ws_client, applied):
    await add_loop(hass, hass_ws_client)
    await pick(hass, LOOP, "Mix")
    coordinator = entry.runtime_data
    select = device.select

    async def lost(name):
        if applied:
            await select(name)
        raise NanoleafError("TimeoutError")

    with patch.object(device, "select", lost), pytest.raises(HomeAssistantError):
        await coordinator.async_next()
    for _ in range(2):
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(LOOP).state == "Mix"
    assert hass.states.get(SCENE).state == ("C" if applied else "B")


async def test_loop_waits_while_off_and_survives_outage(
    hass, entry, device, hass_ws_client, freezer
):
    await add_loop(hass, hass_ws_client)
    await pick(hass, LOOP, "Mix")
    device.now = replace(device.now, on=False)
    await forward(hass, freezer, 16)
    calls = len(device.log)
    await forward(hass, freezer, 200)
    assert len(device.log) == calls
    device.now = replace(device.now, on=True)
    await forward(hass, freezer, 16)
    assert hass.states.get(LOOP).state == "Mix"

    device.online = False
    await forward(hass, freezer, 16)
    assert hass.states.get(SCENE).state == "unavailable"
    await forward(hass, freezer, 100)
    # After a power cut the device starts with a scene of its own.
    device.online = True
    device.now = replace(device.now, selected="A")
    await forward(hass, freezer, 16)
    assert hass.states.get(LOOP).state == "Mix"
    assert hass.states.get(SCENE).state in ("B", "C")


async def test_loop_edit_and_delete(hass, entry, device, hass_ws_client, freezer):
    await add_loop(hass, hass_ws_client, scenes=[{"name": "Fire", "key": "k"}, "B"])
    await pick(hass, LOOP, "Mix")
    loop_id = hass.states.get(LOOP).attributes["loops"][0]["id"]
    reply, download = await add_loop(
        hass,
        hass_ws_client,
        name="Mix 2",
        scenes=["C", {"name": "Fire", "key": "k"}],
        seconds=10,
        loop_id=loop_id,
    )
    assert reply["success"], reply
    download.assert_not_called()
    assert hass.states.get(LOOP).state == "Mix 2"
    await forward(hass, freezer, 11)
    assert hass.states.get(SCENE).state == "C"
    assert not (await add_loop(hass, hass_ws_client, name="Mix 2"))[0]["success"]
    assert not (await add_loop(hass, hass_ws_client, name="Off"))[0]["success"]
    client = await hass_ws_client(hass)
    assert (await command(client, "loop/delete", loop_id=loop_id))["success"]
    await hass.async_block_till_done()
    assert hass.states.get(LOOP).state == "off"
    assert hass.states.get(LOOP).attributes["loops"] == []


async def test_community_play_and_save(hass, entry, device, hass_ws_client):
    client = await hass_ws_client(hass)
    odd = Scene("A", RANDOM_PLUGIN, False, ("00FF00",), ({"name": "x", "value": 9999},))
    with patch(
        "custom_components.haleaf.websocket.CommunityClient.download", return_value=odd
    ):
        assert (await command(client, "community/play", key="k", name="A"))["success"]
        assert hass.states.get(SCENE).state == "unknown"
        assert hass.states.get(SCENE).attributes["playing"] == "A"
        assert (await command(client, "community/save", key="k", name="A"))[
            "result"
        ] == {"name": "A 2"}
    assert "A 2" in hass.states.get(SCENE).attributes["options"]


async def test_next_without_loop(hass, entry, device):
    button = {"entity_id": "button.strings_scenes_next_scene"}
    for expected in ("B", "C", "A"):
        await hass.services.async_call("button", "press", button, blocking=True)
        assert hass.states.get(SCENE).state == expected


async def test_unknown_loop(hass, entry):
    with pytest.raises(ServiceValidationError):
        await entry.runtime_data.async_start_loop("nope")


async def test_loop_resumes_after_restart(hass, device, freezer):
    mock_restore_cache(hass, [HAState(LOOP, "Mix")])
    config = MockConfigEntry(
        domain="haleaf",
        unique_id="S1",
        data={"host": "1.2.3.4", "port": 16021, "token": "t"},
        subentries_data=[
            {
                "data": {
                    "scenes": [{"name": "C"}],
                    "seconds": 60,
                    "shuffle": True,
                },
                "subentry_type": "loop",
                "title": "Mix",
                "unique_id": None,
            }
        ],
    )
    config.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(LOOP).state == "Mix"
    assert device.log == []
    await forward(hass, freezer, 61)
    assert hass.states.get(SCENE).state == "C"
    assert await hass.config_entries.async_unload(config.entry_id)


def found(host="1.2.3.4"):
    return ZeroconfServiceInfo(
        ip_address=ip_address(host),
        ip_addresses=[ip_address(host)],
        port=16021,
        hostname="strings.local.",
        type="_nanoleafapi._tcp.local.",
        name="Strings._nanoleafapi._tcp.local.",
        properties={"md": "NL71K2", "eui64": "E1"},
    )


async def discover(hass, **kwargs):
    return await hass.config_entries.flow.async_init(
        "haleaf", context={"source": "zeroconf"}, data=found(**kwargs)
    )


async def test_flow_discovery_pairs_and_follows_address(hass, device):
    flow = await discover(hass)
    assert (flow["type"], flow["step_id"]) == ("form", "pair")
    with patch.object(device, "pair", side_effect=NanoleafAuthError("closed")):
        flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert flow["errors"] == {"base": "not_pairing"}
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert done["type"] == "create_entry"
    assert done["data"]["token"] == "paired"
    await hass.async_block_till_done()
    entry = done["result"]

    moved = await discover(hass, host="1.2.3.5")
    assert moved["reason"] == "already_configured"
    await hass.async_block_till_done()
    assert (entry.data["host"], entry.data["token"]) == ("1.2.3.5", "paired")
    assert entry.state is ConfigEntryState.LOADED


async def test_discovery_of_manual_entry(hass, entry):
    assert (await discover(hass))["reason"] == "already_configured"
    assert entry.data["eui64"] == "E1"
    assert (await discover(hass, host="1.2.3.9"))["reason"] == "already_configured"
    await hass.async_block_till_done()
    assert entry.data["host"] == "1.2.3.9"


async def test_nanoleaf_credentials_are_not_used(hass, device):
    MockConfigEntry(
        domain="nanoleaf", entry_id="n", data={"host": "1.2.3.4", "token": "abc"}
    ).add_to_hass(hass)
    flow = await hass.config_entries.flow.async_init(
        "haleaf", context={"source": "user"}
    )
    assert flow["step_id"] == "manual"
    hass.config_entries.flow.async_abort(flow["flow_id"])

    # Version 1 copied the token: it is dropped, and HALeaf asks to pair.
    old = MockConfigEntry(
        domain="haleaf",
        unique_id="S1",
        version=1,
        data={
            "host": "1.2.3.4",
            "port": 16021,
            "token": "abc",
            "nanoleaf_entry_id": "n",
        },
    )
    old.add_to_hass(hass)
    await hass.config_entries.async_setup(old.entry_id)
    await hass.async_block_till_done()
    assert old.data == {"host": "1.2.3.4", "port": 16021}
    assert old.state is ConfigEntryState.SETUP_ERROR
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == "reauth"
    done = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": "1.2.3.4", "port": 16021}
    )
    assert done["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert old.data["token"] == "paired"
    assert old.state is ConfigEntryState.LOADED


async def test_flow_manual_pairs_without_token(hass, device):
    flow = await hass.config_entries.flow.async_init(
        "haleaf", context={"source": "user"}
    )
    assert flow["step_id"] == "manual"
    device.online = False
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": "1.2.3.4", "port": 16021}
    )
    assert flow["errors"] == {"base": "cannot_connect"}
    device.online = True
    done = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": "1.2.3.4", "port": 16021}
    )
    assert done["type"] == "create_entry"
    assert done["data"]["token"] == "paired"


def test_variants_keep_the_motion():
    options = (
        {"name": "mainColorProb", "value": 67.99},
        {"name": "loop", "value": 1},
        {"name": "scale", "value": 2.93},
    )
    exact, plain, random = variants(
        Scene("X", "own", True, ("FF0000",), options), {"own"}
    )
    assert [o["value"] for o in exact.options] == [68, True, 2.93]
    assert exact.options[1]["value"] is True
    assert (exact.plugin, exact.rhythm) == (plain.plugin, plain.rhythm) == ("own", True)
    assert plain.options == ()
    assert (random.plugin, random.rhythm) == (RANDOM_PLUGIN, False)
    assert variants(Scene("X", "other"), {"own"})[0].plugin == RANDOM_PLUGIN
