"""Select platform for Household Health & Fasting (Schedule Mode + Female Life-Stage & Symptoms)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    FEMALE_LIFE_STAGES,
    FEMALE_SYMPTOMS,
    ROUTINE_MODES,
    SEX_FEMALE,
    SHIFT_MODES,
)
from .coordinator import PersonHealthCoordinator
from .entity import PersonHealthEntity


class ScheduleModeSelect(PersonHealthEntity, SelectEntity):
    """Shift schedule mode (when work calendar attached) or Fasting routine mode."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: PersonHealthCoordinator) -> None:
        """Initialize schedule mode selector."""
        super().__init__(coordinator, "schedule_mode", "Schedule Mode")
        self._attr_options = SHIFT_MODES if coordinator.has_work_calendar else ROUTINE_MODES

    @property
    def current_option(self) -> str:
        cur = str(self.coordinator.state.get("schedule_mode", self._attr_options[0]))
        return cur if cur in self._attr_options else self._attr_options[0]

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_select_schedule_mode(option, from_auto_sync=False)


class SimpleStateSelect(PersonHealthEntity, SelectEntity):
    """Generic persisted select entity on a Person Device."""

    def __init__(
        self,
        coordinator: PersonHealthCoordinator,
        key: str,
        name: str,
        icon: str,
        options: list[str],
        state_key: str,
    ) -> None:
        """Initialize select."""
        super().__init__(coordinator, key, name)
        self._attr_icon = icon
        self._attr_options = options
        self._state_key = state_key

    @property
    def current_option(self) -> str:
        cur = str(self.coordinator.state.get(self._state_key, self._attr_options[0]))
        return cur if cur in self._attr_options else self._attr_options[0]

    async def async_select_option(self, option: str) -> None:
        self.coordinator.state[self._state_key] = option
        self.coordinator.async_save()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up select entities for this Person Device."""
    coord: PersonHealthCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SelectEntity] = [ScheduleModeSelect(coord)]

    if coord.sex_profile == SEX_FEMALE:
        entities.extend(
            [
                SimpleStateSelect(
                    coord,
                    "female_life_stage",
                    "Female Life Stage",
                    "mdi:heart-cog-outline",
                    FEMALE_LIFE_STAGES,
                    "female_life_stage",
                ),
                SimpleStateSelect(
                    coord,
                    "cycle_symptom",
                    "Cycle Symptom",
                    "mdi:clipboard-pulse-outline",
                    FEMALE_SYMPTOMS,
                    "cycle_symptom",
                ),
            ]
        )

    async_add_entities(entities)
