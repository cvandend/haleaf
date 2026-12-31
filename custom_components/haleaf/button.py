"""Next scene."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import HALeafConfigEntry
from .entity import HALeafEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HALeafConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    async_add_entities([NextSceneButton(entry.runtime_data, "next_scene")])


class NextSceneButton(HALeafEntity, ButtonEntity):
    """Goes to the next scene of the loop, or of the list."""

    async def async_press(self) -> None:
        """Go to the next scene."""
        await self.coordinator.async_next()
