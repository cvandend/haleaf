"""Base entity."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HALeafCoordinator


class HALeafEntity(CoordinatorEntity[HALeafCoordinator]):
    """An entity of one device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: HALeafCoordinator, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        info = coordinator.info
        self._attr_unique_id = f"{info['serialNo']}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, info["serialNo"])},
            name=f"{info.get('name') or 'Nanoleaf'} scenes",
            manufacturer=info.get("manufacturer"),
            model=info.get("model"),
            sw_version=info.get("firmwareVersion"),
            hw_version=info.get("hardwareVersion"),
        )
