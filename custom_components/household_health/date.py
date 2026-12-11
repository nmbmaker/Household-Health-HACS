"""Date platform for Female Menstrual Cycle Last Period Start Date."""

from __future__ import annotations

from datetime import date

from homeassistant.components.date import DateEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SEX_FEMALE
from .coordinator import PersonHealthCoordinator
from .entity import PersonHealthEntity


class LastPeriodStartDate(PersonHealthEntity, DateEntity):
    """Calendar date picker for Last Period Start Date (Female profile only)."""

    _attr_icon = "mdi:calendar-start"

    def __init__(self, coordinator: PersonHealthCoordinator) -> None:
        """Initialize date entity."""
        super().__init__(coordinator, "last_period_start", "Last Period Start")

    @property
    def native_value(self) -> date | None:
        iso_str = str(self.coordinator.state.get("last_period_iso") or "").strip()
        if not iso_str:
            return None
        try:
            return date.fromisoformat(iso_str)
        except ValueError:
            return None

    async def async_set_value(self, value: date) -> None:
        self.coordinator.state["last_period_iso"] = value.isoformat()
        self.coordinator.async_save()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up date entities (only added for Female Health profiles)."""
    coord: PersonHealthCoordinator = hass.data[DOMAIN][entry.entry_id]
    if coord.sex_profile == SEX_FEMALE:
        async_add_entities([LastPeriodStartDate(coord)])
