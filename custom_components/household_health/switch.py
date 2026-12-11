"""Switch platform for Household Health & Fasting (Fasting Active, Auto-Sync, Habits & Sex Supplements)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SEX_FEMALE, SEX_MALE
from .coordinator import PersonHealthCoordinator
from .entity import PersonHealthEntity


class FastingActiveSwitch(PersonHealthEntity, SwitchEntity):
    """Switch representing active fast vs open eating window."""

    _attr_icon = "mdi:timer-sand"

    def __init__(self, coordinator: PersonHealthCoordinator) -> None:
        """Initialize fasting switch."""
        super().__init__(coordinator, "fasting_active", "Fasting Active")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.state.get("fasting_active", False))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_start_fast(0.0)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_break_fast(0.0)


class SimpleStateSwitch(PersonHealthEntity, SwitchEntity):
    """Persisted boolean toggle on a Person Device."""

    def __init__(
        self,
        coordinator: PersonHealthCoordinator,
        key: str,
        name: str,
        icon: str,
        state_key: str,
    ) -> None:
        """Initialize switch."""
        super().__init__(coordinator, key, name)
        self._attr_icon = icon
        self._state_key = state_key

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.state.get(self._state_key, False))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.state[self._state_key] = True
        self.coordinator.async_save()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.state[self._state_key] = False
        self.coordinator.async_save()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up switches for this Person Device."""
    coord: PersonHealthCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SwitchEntity] = [
        FastingActiveSwitch(coord),
        SimpleStateSwitch(
            coord,
            "phone_alerts_enabled",
            "Phone Alerts Enabled",
            "mdi:bell-ring-outline",
            "phone_alerts_enabled",
        ),
        SimpleStateSwitch(
            coord,
            "vitamins_taken",
            "Vitamins Taken",
            "mdi:pill",
            "vitamins_taken",
        ),
        SimpleStateSwitch(
            coord,
            "workout_completed",
            "Workout Completed",
            "mdi:dumbbell",
            "workout_completed",
        ),
    ]

    if coord.has_work_calendar:
        entities.append(
            SimpleStateSwitch(
                coord,
                "auto_shift_sync",
                "Auto Shift Sync",
                "mdi:calendar-sync",
                "auto_shift_sync",
            )
        )

    if coord.sex_profile == SEX_MALE:
        entities.append(
            SimpleStateSwitch(
                coord,
                "creatine_taken",
                "Creatine Taken",
                "mdi:lightning-bolt-circle",
                "creatine_taken",
            )
        )
    elif coord.sex_profile == SEX_FEMALE:
        entities.append(
            SimpleStateSwitch(
                coord,
                "iron_or_prenatal_taken",
                "Iron or Prenatal Taken",
                "mdi:medication-outline",
                "iron_or_prenatal_taken",
            )
        )

    async_add_entities(entities)
