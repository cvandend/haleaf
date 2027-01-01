"""State, scenes and loops of one device."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import logging
import random
from types import MappingProxyType
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    NanoleafAuthError,
    NanoleafClient,
    NanoleafError,
    NanoleafRejected,
    Scene,
    State,
    send_scene,
)
from .const import (
    CONF_SCENES,
    CONF_SECONDS,
    CONF_SHUFFLE,
    DOMAIN,
    LOOP_OFF,
    SCAN_INTERVAL,
    SCENES_INTERVAL,
    SUBENTRY_LOOP,
)

_LOGGER = logging.getLogger(__name__)

type HALeafConfigEntry = ConfigEntry[HALeafCoordinator]


@dataclass(frozen=True, slots=True)
class Step:
    """A scene in a loop.

    A community scene comes with its content, so it needs no room on the device
    and no internet to play.
    """

    name: str
    key: str | None = None
    scene: Scene | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Step:
        """Rebuild a step from as_dict()."""
        if "key" not in data:
            return cls(data["name"])
        return cls(data["name"], data["key"], Scene.from_dict(data["scene"]))

    @property
    def selected(self) -> str:
        """Return the name the device reports: none for a scene not stored on it."""
        return "" if self.scene else self.name

    def as_dict(self) -> dict[str, Any]:
        """Return the step in the form the loop stores."""
        if self.scene is None:
            return {"name": self.name}
        return {"name": self.name, "key": self.key, "scene": self.scene.as_dict()}


@dataclass(frozen=True, slots=True)
class Loop:
    """A list of scenes that play one after the other."""

    id: str
    name: str
    scenes: tuple[Step, ...]
    seconds: int
    shuffle: bool


class HALeafCoordinator(DataUpdateCoordinator[State]):
    """Polls the device and runs the active loop."""

    config_entry: HALeafConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: HALeafConfigEntry,
        client: NanoleafClient,
        info: dict[str, Any],
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self.info = info
        self.scenes: dict[str, Scene] = {}
        self.loop_id: str | None = None
        self.next_change: datetime | None = None
        self._plugins: set[str] = set()
        self._preview: str | None = None
        self._scenes_read = 0.0
        self._queue: list[Step] = []
        self._step: Step | None = None
        # Sent without an answer: the device may have applied it or not.
        self._unconfirmed: Step | None = None
        self._cancel_timer: CALLBACK_TYPE | None = None
        # One request at a time, so a poll never overwrites a newer command.
        self._lock = asyncio.Lock()

    async def _async_setup(self) -> None:
        try:
            self._plugins = await self.client.plugins()
        except NanoleafAuthError as err:
            raise ConfigEntryAuthFailed from err
        except NanoleafError as err:
            raise UpdateFailed(str(err)) from err

    async def _async_update_data(self) -> State:
        async with self._lock:
            try:
                state = await self.client.state()
                if (
                    self.hass.loop.time() - self._scenes_read > SCENES_INTERVAL
                    or not self.scenes
                    or (state.selected and state.selected not in self.scenes)
                ):
                    await self._read_scenes()
                state = await self._follow_loop(state)
                if state.selected or state.color_mode != "effect":
                    self._preview = None
            except NanoleafAuthError as err:
                raise ConfigEntryAuthFailed from err
            except NanoleafError as err:
                raise UpdateFailed(str(err)) from err
            return state

    async def _read_scenes(self) -> None:
        self.scenes = await self.client.scenes()
        self._scenes_read = self.hass.loop.time()

    async def _follow_loop(self, state: State) -> State:
        """Stop the loop when another scene was picked outside HALeaf."""
        if not self.loop_id or not self._step or not state.on:
            return state
        unconfirmed, self._unconfirmed = self._unconfirmed, None
        if self._shows(state, self._step):
            return state
        if unconfirmed and self._shows(state, unconfirmed):
            self._step = unconfirmed
            return state
        if self.last_update_success and self.data and self.data.on:
            self._clear_loop()
            return state
        # Back from a power cut or from off: carry on where the loop was.
        await self._send(self._step)
        return replace(state, selected=self._step.selected, color_mode="effect")

    @staticmethod
    def _shows(state: State, step: Step) -> bool:
        return state.color_mode == "effect" and state.selected == step.selected

    @property
    def scene(self) -> str | None:
        """Return the name of the scene that plays."""
        if self.data.color_mode != "effect":
            return None
        return self.data.selected or self._preview

    @asynccontextmanager
    async def _command(self) -> AsyncIterator[None]:
        """Send commands and turn failures into errors the user can read."""
        async with self._lock:
            try:
                yield
            except NanoleafRejected as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="rejected"
                ) from err
            except NanoleafError as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="cannot_connect"
                ) from err

    async def _turn_on(self) -> None:
        if not self.data.on:
            await self.client.set_state(on=True)

    async def _send(self, step: Step) -> None:
        if step.scene is None:
            await self.client.select(step.name)
            self._preview = None
            return
        await send_scene(self.client.display, step.scene, self._plugins)
        self._preview = step.name

    async def _play(self, step: Step, loop_id: str | None = None) -> None:
        async with self._command():
            if loop_id != self.loop_id:
                return  # the loop was stopped or changed while waiting
            if loop_id:
                self._unconfirmed = step
            await self._send(step)
            if loop_id:
                # Not before the lock is held: a poll that is still running
                # reports the previous scene and would stop the loop.
                self._step, self._unconfirmed = step, None
            await self._turn_on()
            self.async_set_updated_data(
                replace(
                    self.data,
                    on=True,
                    color_mode="effect",
                    selected=step.selected,
                )
            )

    # Commands

    async def async_turn_off(self) -> None:
        """Turn off; an active loop waits until the lights are on again."""
        async with self._command():
            await self.client.set_state(on=False)
            self.async_set_updated_data(replace(self.data, on=False))

    async def async_turn_on(
        self,
        *,
        brightness: int | None = None,
        hs: tuple[float, float] | None = None,
        kelvin: int | None = None,
    ) -> None:
        """Turn on, with an optional brightness and color."""
        async with self._command():
            new = replace(self.data, on=True)
            if hs is not None:
                hue, sat = round(hs[0]), round(hs[1])
                await self.client.set_state(hue=hue, sat=sat)
                new = replace(new, hue=hue, saturation=sat, color_mode="hs")
            elif kelvin is not None:
                await self.client.set_state(ct=kelvin)
                new = replace(new, kelvin=kelvin, color_mode="ct")
            await self._turn_on()
            if brightness is not None:
                await self.client.set_state(brightness=brightness)
                new = replace(new, brightness=brightness)
            if new.color_mode != "effect":
                self._clear_loop()
            self.async_set_updated_data(new)

    async def async_play(self, name: str) -> None:
        """Play a stored scene and stop the loop."""
        if name not in self.scenes:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_scene",
                translation_placeholders={"scene": name},
            )
        self._clear_loop()
        await self._play(Step(name))

    async def async_preview(self, scene: Scene) -> None:
        """Play a scene from the library without storing it."""
        self._clear_loop()
        await self._play(Step(scene.name, "", scene))

    async def async_save(self, scene: Scene) -> str:
        """Store a scene from the library on the device and return its name."""
        async with self._command():
            await self._read_scenes()
            name, number = scene.name, 2
            while name in self.scenes:
                name, number = f"{scene.name} {number}", number + 1
            await send_scene(self.client.add, replace(scene, name=name), self._plugins)
            await self._read_scenes()
        self.async_update_listeners()
        return name

    # Loops

    @property
    def loops(self) -> dict[str, Loop]:
        """Return the loops by name."""
        return {
            sub.title: Loop(
                id=sub.subentry_id,
                name=sub.title,
                scenes=tuple(Step.from_dict(step) for step in sub.data[CONF_SCENES]),
                seconds=sub.data[CONF_SECONDS],
                shuffle=sub.data[CONF_SHUFFLE],
            )
            for sub in self.config_entry.subentries.values()
            if sub.subentry_type == SUBENTRY_LOOP
        }

    @property
    def active_loop(self) -> Loop | None:
        """Return the loop that is active."""
        return next((lp for lp in self.loops.values() if lp.id == self.loop_id), None)

    def check_loop_name(self, name: str, loop_id: str | None = None) -> bool:
        """Return whether a loop can have this name."""
        used = self.loops.get(name)
        return (
            bool(name)
            and name.casefold() != LOOP_OFF
            and (used is None or used.id == loop_id)
        )

    @callback
    def async_save_loop(
        self, loop_id: str | None, name: str, data: dict[str, Any]
    ) -> None:
        """Create or change a loop."""
        entries = self.hass.config_entries
        if loop_id is None:
            entries.async_add_subentry(
                self.config_entry,
                ConfigSubentry(
                    data=MappingProxyType(data),
                    subentry_type=SUBENTRY_LOOP,
                    title=name,
                    unique_id=None,
                ),
            )
        else:
            entries.async_update_subentry(
                self.config_entry,
                self.config_entry.subentries[loop_id],
                title=name,
                data=data,
            )

    @callback
    def async_loops_changed(self) -> None:
        """Apply changed loops: the new list counts from the next scene."""
        self._queue = []
        if (loop := self.active_loop) is None:
            self._clear_loop()
        elif self.next_change and self.next_change > (
            soonest := dt_util.utcnow() + timedelta(seconds=loop.seconds)
        ):
            self._schedule(loop.seconds)
            self.next_change = soonest
        self.async_update_listeners()

    async def async_start_loop(self, name: str) -> None:
        """Start a loop."""
        if (loop := self.loops.get(name)) is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_loop",
                translation_placeholders={"loop": name},
            )
        self._clear_loop()
        self.loop_id = loop.id
        try:
            await self.async_next()
        except HomeAssistantError:
            self._clear_loop()
            raise

    @callback
    def async_resume_loop(self, name: str) -> None:
        """Pick up a loop after a restart, without changing the scene now."""
        if self.loop_id is None and (loop := self.loops.get(name)):
            self.loop_id = loop.id
            self._schedule(loop.seconds)

    @callback
    def async_stop_loop(self) -> None:
        """Stop the loop; the current scene keeps playing."""
        self._clear_loop()
        self.async_update_listeners()

    async def async_next(self) -> None:
        """Go to the next scene of the loop, or of the whole list."""
        loop = self.active_loop
        steps = self._known(
            loop.scenes if loop else [Step(name) for name in self.scenes]
        )
        if not steps:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_scenes"
            )
        if loop is None:
            current = Step(self.scene or "")
            index = steps.index(current) + 1 if current in steps else 0
            await self._play(steps[index % len(steps)])
            return
        # Scheduled first, so a failure does not end the loop.
        self._schedule(loop.seconds)
        self._queue = self._known(self._queue)
        if not self._queue:
            self._queue = steps
            if loop.shuffle:
                random.shuffle(self._queue)
                if self._queue[0] == self._step:
                    self._queue.append(self._queue.pop(0))
        step = self._queue.pop(0)
        if step != self._step or step.name != self.scene:
            await self._play(step, loop.id)
        else:
            self.async_update_listeners()

    def _known(self, steps: Iterable[Step]) -> list[Step]:
        return [step for step in steps if step.scene or step.name in self.scenes]

    def _schedule(self, seconds: float) -> None:
        if self._cancel_timer:
            self._cancel_timer()
        self._cancel_timer = async_call_later(self.hass, seconds, self._tick)
        self.next_change = dt_util.utcnow() + timedelta(seconds=seconds)

    async def _tick(self, _now: datetime) -> None:
        self._cancel_timer = None
        if (loop := self.active_loop) is None:
            return
        if not self.data.on or not self.last_update_success:
            self._schedule(loop.seconds)
            self.async_update_listeners()
            return
        try:
            await self.async_next()
        except HomeAssistantError as err:
            _LOGGER.debug("Loop %s skipped a scene: %s", loop.name, err)

    @callback
    def _clear_loop(self) -> None:
        if self._cancel_timer:
            self._cancel_timer()
            self._cancel_timer = None
        self.loop_id = None
        self.next_change = None
        self._step = None
        self._unconfirmed = None
        self._queue = []

    async def async_shutdown(self) -> None:
        """Stop the loop and the polling."""
        self._clear_loop()
        await super().async_shutdown()
