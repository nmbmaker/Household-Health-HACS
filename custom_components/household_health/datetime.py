"""DateTime platform for Next Planned Sleep Target."""

from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import PersonHealthCoordinator
from .entity import PersonHealthEntity


class NextSleepTargetDateTime(PersonHealthEntity, DateTimeEntity):
    """Timezone-aware DateTime entity for Next Planned Sleep Time."""

    _attr_icon = "mdi:sleep"

    def __init__(self, coordinator: PersonHealthCoordinator) -> None:
        """Initialize sleep target datetime."""
        super().__init__(coordinator, "next_sleep_target", "Next Sleep Target")

    @property
    def native_value(self) -> datetime | None:
        ts = float(self.coordinator.state.get("next_sleep_ts", 0.0))
        if ts <= 0:
            return None
        return datetime.fromtimestamp(ts, tz=timezone.utc)

    async def async_set_value(self, value: datetime) -> None:
        self.coordinator.state["next_sleep_ts"] = value.timestamp()
        self.coordinator.async_save()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up datetime entities for this Person Device."""
    coord: PersonHealthCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([NextSleepTargetDateTime(coord)])
