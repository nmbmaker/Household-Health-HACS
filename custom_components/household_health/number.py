"""Number platform for Household Health & Fasting (targets, macros, body weight & measurements)."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfLength, UnitOfMass, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SEX_FEMALE
from .coordinator import PersonHealthCoordinator
from .entity import PersonHealthEntity


@dataclass(frozen=True, kw_only=True)
class HealthNumberDescription(NumberEntityDescription):
    """Describe a Household Health number input."""

    state_key: str
    is_weight: bool = False
    is_int: bool = False


CORE_NUMBERS: tuple[HealthNumberDescription, ...] = (
    HealthNumberDescription(
        key="fasting_target_hours",
        state_key="fasting_target_hours",
        name="Fasting Target Hours",
        icon="mdi:bullseye-arrow",
        native_min_value=10.0,
        native_max_value=24.0,
        native_step=0.5,
        native_unit_of_measurement=UnitOfTime.HOURS,
        mode=NumberMode.SLIDER,
    ),
    HealthNumberDescription(
        key="eating_window_hours",
        state_key="eating_window_hours",
        name="Eating Window Hours",
        icon="mdi:silverware-fork-knife",
        native_min_value=4.0,
        native_max_value=14.0,
        native_step=0.5,
        native_unit_of_measurement=UnitOfTime.HOURS,
        mode=NumberMode.SLIDER,
    ),
    HealthNumberDescription(
        key="caffeine_cutoff_hours",
        state_key="caffeine_cutoff_hours",
        name="Caffeine Cutoff Hours",
        icon="mdi:coffee-off-outline",
        native_min_value=4.0,
        native_max_value=10.0,
        native_step=0.5,
        native_unit_of_measurement=UnitOfTime.HOURS,
        mode=NumberMode.SLIDER,
    ),
    HealthNumberDescription(
        key="max_caffeine_servings",
        state_key="max_caffeine_servings",
        name="Max Caffeine Servings",
        icon="mdi:lightning-bolt-outline",
        native_min_value=1,
        native_max_value=6,
        native_step=1,
        native_unit_of_measurement="servings",
        mode=NumberMode.SLIDER,
        is_int=True,
    ),
    HealthNumberDescription(
        key="calories_today",
        state_key="calories_today",
        name="Calories Today",
        icon="mdi:fire",
        native_min_value=0,
        native_max_value=8000,
        native_step=10,
        native_unit_of_measurement="kcal",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="calorie_target",
        state_key="calorie_target",
        name="Calorie Target",
        icon="mdi:fire-circle",
        native_min_value=1000,
        native_max_value=5000,
        native_step=50,
        native_unit_of_measurement="kcal",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="protein_today",
        state_key="protein_g_today",
        name="Protein Today",
        icon="mdi:food-drumstick",
        native_min_value=0,
        native_max_value=500,
        native_step=1,
        native_unit_of_measurement="g",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="protein_target",
        state_key="protein_target_g",
        name="Protein Target",
        icon="mdi:food-steak",
        native_min_value=40,
        native_max_value=350,
        native_step=5,
        native_unit_of_measurement="g",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="carbs_today",
        state_key="carbs_g_today",
        name="Carbs Today",
        icon="mdi:bread-slice-outline",
        native_min_value=0,
        native_max_value=800,
        native_step=1,
        native_unit_of_measurement="g",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="carb_limit",
        state_key="carb_limit_g",
        name="Carb Limit",
        icon="mdi:barley",
        native_min_value=15,
        native_max_value=500,
        native_step=5,
        native_unit_of_measurement="g",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="fiber_today",
        state_key="fiber_g_today",
        name="Fiber Today",
        icon="mdi:leaf",
        native_min_value=0,
        native_max_value=150,
        native_step=1,
        native_unit_of_measurement="g",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="fiber_target",
        state_key="fiber_target_g",
        name="Fiber Target",
        icon="mdi:leaf-circle-outline",
        native_min_value=15,
        native_max_value=80,
        native_step=1,
        native_unit_of_measurement="g",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="water_today",
        state_key="water_oz_today",
        name="Water Today",
        icon="mdi:water",
        native_min_value=0,
        native_max_value=300,
        native_step=4,
        native_unit_of_measurement="oz",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="water_target",
        state_key="water_target_oz",
        name="Water Target",
        icon="mdi:cup-water",
        native_min_value=32,
        native_max_value=220,
        native_step=8,
        native_unit_of_measurement="oz",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="current_weight",
        state_key="weight_lbs",
        name="Current Weight",
        icon="mdi:scale-bathroom",
        native_min_value=0.0,
        native_max_value=400.0,
        native_step=0.1,
        native_unit_of_measurement=UnitOfMass.POUNDS,
        mode=NumberMode.BOX,
        is_weight=True,
    ),
    HealthNumberDescription(
        key="goal_weight",
        state_key="goal_weight_lbs",
        name="Goal Weight",
        icon="mdi:flag-checkered",
        native_min_value=0.0,
        native_max_value=400.0,
        native_step=0.5,
        native_unit_of_measurement=UnitOfMass.POUNDS,
        mode=NumberMode.BOX,
    ),
    HealthNumberDescription(
        key="sleep_hours_logged",
        state_key="sleep_hours_logged",
        name="Sleep Hours Logged",
        icon="mdi:sleep",
        native_min_value=0.0,
        native_max_value=14.0,
        native_step=0.25,
        native_unit_of_measurement=UnitOfTime.HOURS,
        mode=NumberMode.BOX,
    ),
    HealthNumberDescription(
        key="waist_circumference",
        state_key="waist_inches",
        name="Waist Circumference",
        icon="mdi:tape-measure",
        native_min_value=0.0,
        native_max_value=65.0,
        native_step=0.25,
        native_unit_of_measurement=UnitOfLength.INCHES,
        mode=NumberMode.BOX,
    ),
    HealthNumberDescription(
        key="neck_circumference",
        state_key="neck_inches",
        name="Neck Circumference",
        icon="mdi:tape-measure",
        native_min_value=0.0,
        native_max_value=26.0,
        native_step=0.25,
        native_unit_of_measurement=UnitOfLength.INCHES,
        mode=NumberMode.BOX,
    ),
)

SHIFT_ONLY_NUMBERS: tuple[HealthNumberDescription, ...] = (
    HealthNumberDescription(
        key="post_shift_sleep_delay",
        state_key="post_shift_sleep_delay_min",
        name="Post Shift Sleep Delay",
        icon="mdi:car-clock",
        native_min_value=15,
        native_max_value=180,
        native_step=5,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        mode=NumberMode.SLIDER,
        is_int=True,
    ),
)

FEMALE_ONLY_NUMBERS: tuple[HealthNumberDescription, ...] = (
    HealthNumberDescription(
        key="hip_circumference",
        state_key="hip_inches",
        name="Hip Circumference",
        icon="mdi:tape-measure",
        native_min_value=0.0,
        native_max_value=70.0,
        native_step=0.25,
        native_unit_of_measurement=UnitOfLength.INCHES,
        mode=NumberMode.BOX,
    ),
    HealthNumberDescription(
        key="cycle_length_days",
        state_key="cycle_length_days",
        name="Cycle Length Days",
        icon="mdi:calendar-range",
        native_min_value=21,
        native_max_value=42,
        native_step=1,
        native_unit_of_measurement="days",
        mode=NumberMode.BOX,
        is_int=True,
    ),
    HealthNumberDescription(
        key="period_duration_days",
        state_key="period_duration_days",
        name="Period Duration Days",
        icon="mdi:water-circle",
        native_min_value=2,
        native_max_value=10,
        native_step=1,
        native_unit_of_measurement="days",
        mode=NumberMode.BOX,
        is_int=True,
    ),
)


class PersonHealthNumber(PersonHealthEntity, NumberEntity):
    """Representation of a Household Health number input."""

    entity_description: HealthNumberDescription

    def __init__(
        self, coordinator: PersonHealthCoordinator, description: HealthNumberDescription
    ) -> None:
        """Initialize number."""
        super().__init__(coordinator, description.key, str(description.name))
        self.entity_description = description

    @property
    def native_value(self) -> float:
        val = float(self.coordinator.state.get(self.entity_description.state_key, 0.0))
        return int(round(val)) if self.entity_description.is_int else val

    async def async_set_native_value(self, value: float) -> None:
        if self.entity_description.is_weight:
            await self.coordinator.async_set_weight(value)
            return
        self.coordinator.state[self.entity_description.state_key] = (
            int(round(value)) if self.entity_description.is_int else float(value)
        )
        self.coordinator.async_save()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up number entities for this Person Device."""
    coord: PersonHealthCoordinator = hass.data[DOMAIN][entry.entry_id]
    descriptions: list[HealthNumberDescription] = list(CORE_NUMBERS)
    if coord.has_work_calendar:
        descriptions.extend(SHIFT_ONLY_NUMBERS)
    if coord.sex_profile == SEX_FEMALE:
        descriptions.extend(FEMALE_ONLY_NUMBERS)

    async_add_entities(PersonHealthNumber(coord, desc) for desc in descriptions)
