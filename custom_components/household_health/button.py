"""Button platform for 1-tap actions on each Person Device."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SEX_FEMALE
from .coordinator import PersonHealthCoordinator
from .entity import PersonHealthEntity


@dataclass(frozen=True, kw_only=True)
class HealthButtonDescription(ButtonEntityDescription):
    """Describe a 1-tap action button on a Person Device."""

    press_fn: Callable[[PersonHealthCoordinator], Awaitable[None]]


CORE_BUTTONS: tuple[HealthButtonDescription, ...] = (
    HealthButtonDescription(
        key="start_fast",
        name="Start Fast",
        icon="mdi:play-circle",
        press_fn=lambda c: c.async_start_fast(0.0),
    ),
    HealthButtonDescription(
        key="break_fast",
        name="Break Fast",
        icon="mdi:silverware",
        press_fn=lambda c: c.async_break_fast(0.0),
    ),
    HealthButtonDescription(
        key="backdate_30m",
        name="Backdate 30m",
        icon="mdi:history",
        press_fn=lambda c: c.async_backdate_active_phase(30.0),
    ),
    HealthButtonDescription(
        key="extend_window_1h",
        name="Extend Window 1h",
        icon="mdi:clock-plus-outline",
        press_fn=lambda c: c.async_extend_window(1.0),
    ),
    HealthButtonDescription(
        key="add_water_16oz",
        name="Add Water 16oz",
        icon="mdi:cup",
        press_fn=lambda c: c.async_log_intake(water_oz=16.0),
    ),
    HealthButtonDescription(
        key="add_water_32oz",
        name="Add Water 32oz",
        icon="mdi:bottle-soda-classic-outline",
        press_fn=lambda c: c.async_log_intake(water_oz=32.0),
    ),
    HealthButtonDescription(
        key="log_caffeine",
        name="Log Caffeine",
        icon="mdi:lightning-bolt",
        press_fn=lambda c: c.async_log_intake(caffeine_servings=1),
    ),
    HealthButtonDescription(
        key="log_electrolyte",
        name="Log Electrolyte",
        icon="mdi:water-plus",
        press_fn=lambda c: c.async_log_intake(electrolyte_servings=1),
    ),
    HealthButtonDescription(
        key="log_protein_snack",
        name="Log Protein Snack",
        icon="mdi:food-steak",
        press_fn=lambda c: c.async_log_intake(
            calories=180.0, protein_g=20.0, carbs_g=6.0, protein_snacks=1
        ),
    ),
    HealthButtonDescription(
        key="reset_daily_cycle",
        name="Reset Daily Cycle",
        icon="mdi:restart",
        press_fn=lambda c: c.async_reset_cycle(),
    ),
)

FEMALE_BUTTONS: tuple[HealthButtonDescription, ...] = (
    HealthButtonDescription(
        key="log_period_today",
        name="Log Period Today",
        icon="mdi:calendar-heart",
        press_fn=lambda c: c.async_log_period_today(),
    ),
)


class PersonHealthButton(PersonHealthEntity, ButtonEntity):
    """Representation of a 1-tap Person Health button."""

    entity_description: HealthButtonDescription

    def __init__(
        self, coordinator: PersonHealthCoordinator, description: HealthButtonDescription
    ) -> None:
        """Initialize button."""
        super().__init__(coordinator, description.key, str(description.name))
        self.entity_description = description

    async def async_press(self) -> None:
        await self.entity_description.press_fn(self.coordinator)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up buttons for this Person Device."""
    coord: PersonHealthCoordinator = hass.data[DOMAIN][entry.entry_id]
    descriptions = list(CORE_BUTTONS)
    if coord.sex_profile == SEX_FEMALE:
        descriptions.extend(FEMALE_BUTTONS)
    async_add_entities(PersonHealthButton(coord, desc) for desc in descriptions)
