"""Client for the Nanoleaf Matter WiFi Essentials Open API.

https://nanoleaf.atlassian.net/wiki/spaces/nlapid/pages/2296381472
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
import json
from typing import Any

import aiohttp

RANDOM_PLUGIN = "ba632d3e-9c2b-4413-a965-510c839b3f71"
_DECIMAL_OPTIONS = {"scale", "evolutionSpeed", "stretch"}
_TIMEOUT = aiohttp.ClientTimeout(total=8)


class NanoleafError(Exception):
    """The device could not be reached or gave an unusable answer."""


class NanoleafAuthError(NanoleafError):
    """The device refused the token."""


class NanoleafRejected(NanoleafError):
    """The device refused the command."""


@dataclass(frozen=True, slots=True)
class Scene:
    """A scene: motion, options and colors."""

    name: str
    plugin: str
    rhythm: bool = False
    palette: tuple[str, ...] = ()
    options: tuple[dict[str, Any], ...] = field(default=())

    @classmethod
    def from_device(cls, item: dict[str, Any]) -> Scene:
        """Build from one entry of a requestAll reply."""
        return cls(
            name=str(item["animName"]),
            plugin=str(item.get("pluginUuid", "")),
            rhythm=item.get("pluginType") == "rhythm",
            palette=tuple(str(c) for c in item.get("hexPalette") or ()),
            options=tuple(item.get("pluginOptions") or ()),
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Scene:
        """Rebuild a scene from as_dict()."""
        return cls(
            name=data["name"],
            plugin=data["plugin"],
            rhythm=data["rhythm"],
            palette=tuple(data["palette"]),
            options=tuple(data["options"]),
        )

    def as_dict(self) -> dict[str, Any]:
        """Return the scene in a form that can be stored."""
        return {
            "name": self.name,
            "plugin": self.plugin,
            "rhythm": self.rhythm,
            "palette": list(self.palette),
            "options": list(self.options),
        }

    def as_write(self, command: str) -> dict[str, Any]:
        """Return the body of a display or add command."""
        return {
            "write": {
                "command": command,
                "animType": "plugin",
                "animName": self.name,
                "colorType": "HSB",
                "hexPalette": list(self.palette),
                "pluginType": "rhythm" if self.rhythm else "color",
                "pluginUuid": self.plugin,
                "pluginOptions": list(self.options),
            }
        }


@dataclass(frozen=True, slots=True)
class State:
    """What the lights are doing."""

    on: bool
    brightness: int
    hue: int
    saturation: int
    kelvin: int
    color_mode: str
    selected: str


class NanoleafClient:
    """Talks to one device."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, port: int, token: str = ""
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._base = f"http://{f'[{host}]' if ':' in host else host}:{port}/api/v1"
        self._token = token

    async def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> Any:
        # Reads are repeated once: the lights drop a connection now and then.
        attempts = 2 if method == "GET" else 1
        for attempt in range(1, attempts + 1):
            try:
                async with self._session.request(
                    method, f"{self._base}/{path}", json=body, timeout=_TIMEOUT
                ) as response:
                    if response.status in (401, 403):
                        raise NanoleafAuthError("token refused")
                    if response.status >= 400:
                        raise NanoleafRejected(f"HTTP {response.status}")
                    text = await response.text()
                    return json.loads(text) if text.strip() else None
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                if attempt == attempts:
                    # The URL holds the token, so only the kind of error is told.
                    raise NanoleafError(type(err).__name__) from None
                await asyncio.sleep(0.5)
        return None

    async def pair(self) -> str:
        """Ask for a token; works for 30 s after "Connect to API" in the app."""
        reply = await self._request("POST", "new")
        try:
            self._token = str(reply["auth_token"])
        except (KeyError, TypeError) as err:
            raise NanoleafError("no token in reply") from err
        return self._token

    async def info(self) -> dict[str, Any]:
        """Return the device information."""
        reply = await self._request("GET", f"{self._token}/")
        if not isinstance(reply, dict) or "serialNo" not in reply:
            raise NanoleafError("unexpected device information")
        return reply

    async def state(self) -> State:
        """Return the state and the selected scene."""
        info = await self.info()
        selected = await self._request("GET", f"{self._token}/effects/select")
        try:
            state = info["state"]
            return State(
                on=bool(state["on"]["value"]),
                brightness=int(state["brightness"]["value"]),
                hue=int(state["hue"]["value"]),
                saturation=int(state["sat"]["value"]),
                kelvin=int(state["ct"]["value"]),
                color_mode=str(state["colorMode"]),
                selected=str(selected["select"]),
            )
        except (KeyError, TypeError, ValueError) as err:
            raise NanoleafError("unexpected state") from err

    async def _effects(self, body: dict[str, Any]) -> Any:
        return await self._request("PUT", f"{self._token}/effects", body)

    async def scenes(self) -> dict[str, Scene]:
        """Return the scenes stored on the device, by name."""
        reply = await self._effects({"write": {"command": "requestAll"}})
        try:
            found = [Scene.from_device(item) for item in reply["animations"]]
        except (KeyError, TypeError) as err:
            raise NanoleafError("unexpected scene list") from err
        return {scene.name: scene for scene in found}

    async def plugins(self) -> set[str]:
        """Return the motions the device can play."""
        reply = await self._effects({"write": {"command": "requestPlugins"}})
        try:
            return {str(uuid) for uuid in reply["pluginUuids"]}
        except (KeyError, TypeError) as err:
            raise NanoleafError("unexpected motion list") from err

    async def set_state(self, **values: bool | int) -> None:
        """Write state values: on, brightness, hue, sat or ct."""
        await self._request(
            "PUT",
            f"{self._token}/state",
            {key: {"value": value} for key, value in values.items()},
        )

    async def select(self, name: str) -> None:
        """Play a stored scene."""
        await self._effects({"select": name})

    async def display(self, scene: Scene) -> None:
        """Play a scene without storing it."""
        await self._effects(scene.as_write("display"))

    async def add(self, scene: Scene) -> None:
        """Store a scene."""
        await self._effects(scene.as_write("add"))


async def send_scene(
    send: Callable[[Scene], Awaitable[None]], scene: Scene, plugins: Iterable[str]
) -> None:
    """Send a scene in the most faithful form the device accepts."""
    *tries, last = variants(scene, plugins)
    for variant in tries:
        try:
            await send(variant)
        except NanoleafRejected:
            continue
        return
    await send(last)


def _option(option: Mapping[str, Any]) -> dict[str, Any]:
    """Return an option with the type the device insists on.

    The community holds values like 67.99 and 1 for true, which it refuses.
    """
    name, value = option["name"], option["value"]
    if name == "loop":
        value = value not in (False, 0, "false")
    elif isinstance(value, float) and name not in _DECIMAL_OPTIONS:
        value = round(value)
    return {"name": name, "value": value}


def variants(scene: Scene, plugins: Iterable[str]) -> list[Scene]:
    """Return the scene in the forms to try, the most faithful one first."""
    random = replace(scene, plugin=RANDOM_PLUGIN, rhythm=False, options=())
    if scene.plugin not in plugins:
        return [random]
    exact = replace(scene, options=tuple(_option(option) for option in scene.options))
    return [exact, replace(scene, options=()), random]
