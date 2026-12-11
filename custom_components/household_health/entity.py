"""Base entity binding all entities of a person to a dedicated Home Assistant Device."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, SEX_MALE
from .coordinator import PersonHealthCoordinator


class PersonHealthEntity(CoordinatorEntity[PersonHealthCoordinator]):
    """Base entity for a Person's Household Health Device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PersonHealthCoordinator, key: str, name: str) -> None:
        """Initialize entity bound to person device."""
        super().__init__(coordinator)
        self._key = key
        self._attr_name = name
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{key}"

        model_label = (
            "Male Health & Shift Profile"
            if coordinator.sex_profile == SEX_MALE
            else "Female Health & Cycle-Synced Profile"
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.entry.entry_id)},
            name=coordinator.person_name,
            manufacturer="Household Health & Fasting",
            model=model_label,
        )
