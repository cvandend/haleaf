"""Client for the public Nanoleaf scene library (Discover in the app)."""

from __future__ import annotations

import asyncio
import colorsys
from typing import Any
from urllib.parse import quote

import aiohttp

from .api import Scene

_API = "https://my.nanoleaf.me/api/v1/effects"
_HEADERS = {"User-Agent": "HALeaf"}
_TIMEOUT = aiohttp.ClientTimeout(total=20)
_NAME_LENGTH = 32
_PAGE_SIZE = 24


class CommunityError(Exception):
    """The library could not be reached or gave an unusable answer."""


def _palette(colors: Any) -> tuple[str, ...]:
    """Convert hue 0-360, saturation and brightness 0-100 to hex."""
    result = []
    for color in colors if isinstance(colors, list) else ():
        try:
            rgb = colorsys.hsv_to_rgb(
                (float(color["hue"]) % 360) / 360,
                min(max(float(color["saturation"]), 0), 100) / 100,
                min(max(float(color["brightness"]), 0), 100) / 100,
            )
        except (KeyError, TypeError, ValueError):
            continue
        result.append("".join(f"{round(channel * 255):02X}" for channel in rgb))
    return tuple(result)


def _name(value: Any) -> str:
    return " ".join(str(value or "").split())[:_NAME_LENGTH].strip() or "Unnamed"


class CommunityClient:
    """Searches and downloads scenes; needs no account."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialize the client."""
        self._session = session

    async def _json(self, method: str, url: str, body: Any = None) -> dict[str, Any]:
        try:
            async with self._session.request(
                method, url, json=body, headers=_HEADERS, timeout=_TIMEOUT
            ) as response:
                response.raise_for_status()
                reply = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise CommunityError(type(err).__name__) from err
        if not isinstance(reply, dict):
            raise CommunityError("unexpected reply")
        return reply

    async def search(self, query: str, page: int) -> dict[str, Any]:
        """Return one page of scenes, featured ones first."""
        featured, community = await asyncio.gather(
            self._search(query, page, True), self._search(query, page, False)
        )
        scenes = {scene["key"]: scene for scene in (*featured, *community)}
        return {
            "scenes": list(scenes.values()),
            "more": max(len(featured), len(community)) >= _PAGE_SIZE,
        }

    async def _search(
        self, query: str, page: int, featured: bool
    ) -> list[dict[str, Any]]:
        body: dict[str, Any] = {
            "page": page,
            "items": _PAGE_SIZE,
            "featured": featured,
            "sort": "top",
        }
        if query:
            body["query"] = query
        reply = await self._json("POST", f"{_API}/search", body)
        return [
            {
                "key": str(item["key"]),
                "name": _name(item.get("effect_name")),
                "rhythm": item.get("effect_type") == "rhythm",
                "palette": _palette(item.get("palette")),
                "downloads": item.get("downloads") or 0,
            }
            for item in reply.get("data") or ()
            if isinstance(item, dict) and item.get("key")
        ]

    async def download(self, key: str, name: str) -> Scene:
        """Return a scene under the name the search gave it."""
        item = await self._json("GET", f"{_API}/download/{quote(key, safe='=')}")
        palette = _palette(item.get("palette"))
        if not palette:
            raise CommunityError("scene without colors")
        return Scene(
            name=name,
            plugin=str(item.get("pluginUuid", "")),
            rhythm=item.get("pluginType") == "rhythm",
            palette=palette,
            options=tuple(
                {"name": option["name"], "value": option["value"]}
                for option in item.get("pluginOptions") or ()
                if isinstance(option, dict) and {"name", "value"} <= option.keys()
            ),
        )
