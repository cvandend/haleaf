"""Scene and loop pickers."""

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .api import Scene
from .const import LOOP_OFF
from .coordinator import HALeafConfigEntry, HALeafCoordinator
from .entity import HALeafEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HALeafConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the pickers."""
    async_add_entities(
        [SceneSelect(entry.runtime_data), LoopSelect(entry.runtime_data)]
    )


def _look(scene: Scene | None) -> dict[str, Any]:
    """Return what a tile shows; a stored scene is found by its name."""
    if scene is None:
        return {}
    return {"palette": list(scene.palette), "rhythm": scene.rhythm}


class SceneSelect(HALeafEntity, SelectEntity):
    """Picks a stored scene."""

    _unrecorded_attributes = frozenset({"scenes", "playing"})

    def __init__(self, coordinator: HALeafCoordinator) -> None:
        """Initialize the picker."""
        super().__init__(coordinator, "scene")

    @property
    def options(self) -> list[str]:
        """Return the stored scenes."""
        return list(self.coordinator.scenes)

    @property
    def current_option(self) -> str | None:
        """Return the stored scene that plays."""
        scene = self.coordinator.data.selected
        return scene if self.coordinator.scene and scene in self.options else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what the card needs to draw the scenes."""
        return {
            "playing": self.coordinator.scene,
            "scenes": [
                {"name": scene.name, **_look(scene)}
                for scene in self.coordinator.scenes.values()
            ],
        }

    async def async_select_option(self, option: str) -> None:
        """Play a scene."""
        await self.coordinator.async_play(option)


class LoopSelect(HALeafEntity, SelectEntity, RestoreEntity):
    """Starts and stops loops."""

    _unrecorded_attributes = frozenset({"loops", "next_change"})

    def __init__(self, coordinator: HALeafCoordinator) -> None:
        """Initialize the picker."""
        super().__init__(coordinator, "loop")

    async def async_added_to_hass(self) -> None:
        """Carry on with the loop that was active before a restart."""
        await super().async_added_to_hass()
        if last := await self.async_get_last_state():
            self.coordinator.async_resume_loop(last.state)

    @property
    def options(self) -> list[str]:
        """Return the loops."""
        return [LOOP_OFF, *self.coordinator.loops]

    @property
    def current_option(self) -> str:
        """Return the active loop."""
        loop = self.coordinator.active_loop
        return loop.name if loop else LOOP_OFF

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the content of the loops."""
        return {
            "next_change": self.coordinator.next_change,
            "loops": [
                {
                    "id": loop.id,
                    "name": loop.name,
                    "scenes": [
                        {"name": step.name, "key": step.key, **_look(step.scene)}
                        for step in loop.scenes
                    ],
                    "seconds": loop.seconds,
                    "shuffle": loop.shuffle,
                }
                for loop in self.coordinator.loops.values()
            ],
        }

    async def async_select_option(self, option: str) -> None:
        """Start a loop or stop the active one."""
        if option == LOOP_OFF:
            self.coordinator.async_stop_loop()
        else:
            await self.coordinator.async_start_loop(option)
