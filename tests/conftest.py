"""Fixtures: a simulated device."""

from dataclasses import replace
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.haleaf.api import (
    RANDOM_PLUGIN,
    NanoleafError,
    NanoleafRejected,
    Scene,
    State,
)

INFO = {
    "name": "Strings",
    "serialNo": "S1",
    "manufacturer": "Nanoleaf",
    "model": "NL71K2",
    "firmwareVersion": "5.2.59",
    "state": {"ct": {"value": 4700, "min": 2700, "max": 6500}},
}


class FakeDevice:
    """Behaves like an NL71K2, as far as observed."""

    def __init__(self) -> None:
        self.online = True
        self.log: list[tuple] = []
        self.store = {n: Scene(n, RANDOM_PLUGIN, False, ("FF0000",)) for n in "ABC"}
        self.now = State(True, 20, 0, 100, 4700, "effect", "A")

    def _check(self) -> None:
        if not self.online:
            raise NanoleafError("ClientConnectorError")

    async def info(self):
        self._check()
        return INFO

    async def pair(self):
        return "paired"

    async def state(self):
        self._check()
        return self.now

    async def scenes(self):
        self._check()
        return dict(self.store)

    async def plugins(self):
        self._check()
        return {RANDOM_PLUGIN}

    async def set_state(self, **values):
        self._check()
        self.log.append(("state", values))
        if "on" in values:
            self.now = replace(self.now, on=values["on"])
        if "brightness" in values:
            self.now = replace(self.now, brightness=values["brightness"])
        if "hue" in values:
            self.now = replace(
                self.now, hue=values["hue"], color_mode="hs", selected=""
            )

    async def select(self, name):
        self._check()
        self.log.append(("select", name))
        self.now = replace(self.now, selected=name, color_mode="effect")

    async def display(self, scene):
        self._check()
        if scene.plugin != RANDOM_PLUGIN or any(
            o["value"] == 9999 for o in scene.options
        ):
            raise NanoleafRejected("HTTP 400")
        self.log.append(("display", scene.name))
        self.now = replace(self.now, selected="", color_mode="effect")

    async def add(self, scene):
        self._check()
        self.store[scene.name] = scene


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    return


@pytest.fixture
def device():
    fake = FakeDevice()
    with (
        patch("custom_components.haleaf.NanoleafClient", return_value=fake),
        patch("custom_components.haleaf.config_flow.NanoleafClient", return_value=fake),
        patch("custom_components.haleaf.add_extra_js_url"),
    ):
        yield fake


@pytest.fixture
async def entry(hass, device):
    config = MockConfigEntry(
        domain="haleaf",
        title="Strings",
        unique_id="S1",
        data={"host": "1.2.3.4", "port": 16021, "token": "t"},
    )
    config.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config.entry_id)
    await hass.async_block_till_done()
    return config
