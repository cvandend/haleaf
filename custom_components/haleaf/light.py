"""The lights as a whole."""

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import HALeafConfigEntry, HALeafCoordinator
from .entity import HALeafEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HALeafConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the light."""
    async_add_entities([HALeafLight(entry.runtime_data)])


class HALeafLight(HALeafEntity, LightEntity):
    """On/off, brightness, color and scene."""

    _attr_name = None
    _attr_supported_color_modes = {ColorMode.HS, ColorMode.COLOR_TEMP}
    _attr_supported_features = LightEntityFeature.EFFECT

    def __init__(self, coordinator: HALeafCoordinator) -> None:
        """Initialize the light."""
        super().__init__(coordinator, "light")
        ct = coordinator.info["state"]["ct"]
        self._attr_min_color_temp_kelvin = ct["min"]
        self._attr_max_color_temp_kelvin = ct["max"]

    @property
    def is_on(self) -> bool:
        """Return whether the lights are on."""
        return self.coordinator.data.on

    @property
    def brightness(self) -> int:
        """Return the brightness, 0-255."""
        return round(self.coordinator.data.brightness * 2.55)

    @property
    def color_mode(self) -> ColorMode:
        """Return the color mode; a scene counts as a color."""
        if self.coordinator.data.color_mode == "ct":
            return ColorMode.COLOR_TEMP
        return ColorMode.HS

    @property
    def hs_color(self) -> tuple[float, float]:
        """Return hue and saturation."""
        return self.coordinator.data.hue, self.coordinator.data.saturation

    @property
    def color_temp_kelvin(self) -> int:
        """Return the color temperature."""
        return self.coordinator.data.kelvin

    @property
    def effect_list(self) -> list[str]:
        """Return the stored scenes."""
        return list(self.coordinator.scenes)

    @property
    def effect(self) -> str | None:
        """Return the scene that plays."""
        return self.coordinator.scene

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on."""
        if effect := kwargs.get(ATTR_EFFECT):
            await self.coordinator.async_play(effect)
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        await self.coordinator.async_turn_on(
            brightness=None if brightness is None else max(1, round(brightness / 2.55)),
            hs=None if effect else kwargs.get(ATTR_HS_COLOR),
            kelvin=None if effect else kwargs.get(ATTR_COLOR_TEMP_KELVIN),
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        await self.coordinator.async_turn_off()
