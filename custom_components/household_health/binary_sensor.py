"""Binary sensor platform for Household Health & Fasting."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import PersonHealthCoordinator
from .entity import PersonHealthEntity


@dataclass(frozen=True, kw_only=True)
class HealthBinaryDescription(BinarySensorEntityDescription):
    """Describe a Household Health binary sensor."""

    is_on_fn: Callable[[PersonHealthCoordinator], bool]


def _goals_on_track(c: PersonHealthCoordinator) -> bool:
    cal = float(c.state["calories_today"])
    cal_t = max(float(c.effective_calorie_target), 1.0)
    pro = float(c.state["protein_g_today"])
    pro_t = max(float(c.state["protein_target_g"]), 1.0)
    wat = float(c.state["water_oz_today"])
    wat_t = max(float(c.effective_water_target_oz), 1.0)
    return pro >= (pro_t * 0.85) and wat >= (wat_t * 0.85) and cal <= (cal_t * 1.08)


BINARY_SENSORS: tuple[HealthBinaryDescription, ...] = (
    HealthBinaryDescription(
        key="fasting_goal_met",
        name="Fasting Goal Met",
        icon="mdi:check-decagram",
        is_on_fn=lambda c: c.is_fasting_goal_met,
    ),
    HealthBinaryDescription(
        key="caffeine_allowed",
        name="Caffeine Allowed",
        icon="mdi:lightning-bolt",
        is_on_fn=lambda c: c.is_caffeine_allowed,
    ),
    HealthBinaryDescription(
        key="daily_goals_on_track",
        name="Daily Goals On Track",
        icon="mdi:medal-outline",
        is_on_fn=_goals_on_track,
    ),
)


class PersonHealthBinarySensor(PersonHealthEntity, BinarySensorEntity):
    """Representation of a Household Health binary sensor."""

    entity_description: HealthBinaryDescription

    def __init__(
        self, coordinator: PersonHealthCoordinator, description: HealthBinaryDescription
    ) -> None:
        """Initialize binary sensor."""
        super().__init__(coordinator, description.key, str(description.name))
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        return self.entity_description.is_on_fn(self.coordinator)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up binary sensors for this Person Device."""
    coord: PersonHealthCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(PersonHealthBinarySensor(coord, desc) for desc in BINARY_SENSORS)
