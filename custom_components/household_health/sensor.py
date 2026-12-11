"""Sensor platform for Household Health & Fasting (Core + Male/Female specific sensors)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfMass, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import CONF_HEIGHT_INCHES, CONF_PERSON_ENTITY, DOMAIN, SEX_FEMALE, SEX_MALE
from .coordinator import PersonHealthCoordinator
from .entity import PersonHealthEntity


@dataclass(frozen=True, kw_only=True)
class HealthSensorDescription(SensorEntityDescription):
    """Describe a Household Health sensor."""

    value_fn: Callable[[PersonHealthCoordinator], Any]
    attr_fn: Callable[[PersonHealthCoordinator], dict[str, Any]] | None = None
    avail_fn: Callable[[PersonHealthCoordinator], bool] | None = None
    icon_fn: Callable[[PersonHealthCoordinator], str] | None = None


def _cutoff_attrs(c: PersonHealthCoordinator) -> dict[str, Any]:
    sleep_ts = float(c.state["next_sleep_ts"])
    cutoff_h = float(c.state["caffeine_cutoff_hours"])
    if sleep_ts <= 0:
        return {"cutoff_time": "Not Set"}
    cut_dt = dt_util.as_local(
        datetime.fromtimestamp(sleep_ts - (cutoff_h * 3600.0), tz=timezone.utc)
    )
    return {"cutoff_time": cut_dt.strftime("%a %-I:%M %p")}


def _nutrition_summary(c: PersonHealthCoordinator) -> str:
    cal = int(round(float(c.state["calories_today"])))
    cal_t = c.effective_calorie_target
    pro = int(round(float(c.state["protein_g_today"])))
    pro_t = int(round(float(c.state["protein_target_g"])))
    carb = int(round(float(c.state["carbs_g_today"])))
    wat = int(round(float(c.state["water_oz_today"])))
    wat_t = c.effective_water_target_oz
    return f"{cal}/{cal_t} kcal • {pro}/{pro_t}g P • {carb}g C • {wat}/{wat_t} oz"


def _nutrition_attrs(c: PersonHealthCoordinator) -> dict[str, Any]:
    cal_t = max(c.effective_calorie_target, 1)
    pro_t = max(float(c.state["protein_target_g"]), 1.0)
    fib = int(round(float(c.state["fiber_g_today"])))
    fib_t = int(round(float(c.state["fiber_target_g"])))
    return {
        "effective_calorie_target": cal_t,
        "calorie_pct": int(round((float(c.state["calories_today"]) / cal_t) * 100.0)),
        "protein_pct": int(round((float(c.state["protein_g_today"]) / pro_t) * 100.0)),
        "fiber_progress": f"{fib}/{fib_t}g",
        "yesterday_summary": (
            f"{int(c.state['yesterday_calories'])} kcal • "
            f"{int(c.state['yesterday_protein_g'])}g P • "
            f"{int(c.state['yesterday_water_oz'])} oz"
        ),
    }


def _weight_attrs(c: PersonHealthCoordinator) -> dict[str, Any]:
    cur = float(c.state["weight_lbs"])
    goal = float(c.state["goal_weight_lbs"])
    prev = float(c.state["prev_weight_lbs"])
    h_in = float(c.config.get(CONF_HEIGHT_INCHES, 68.0))
    bmi = round((cur / (h_in * h_in)) * 703.0, 1) if (cur > 70 and h_in > 40) else None
    ts = float(c.state["last_weigh_in_ts"])
    last_str = (
        dt_util.as_local(datetime.fromtimestamp(ts, tz=timezone.utc)).strftime("%b %-d, %-I:%M %p")
        if ts > 0
        else "Not Logged"
    )
    return {
        "goal_weight_lbs": round(goal, 1) if goal > 70 else None,
        "lbs_to_goal": round(cur - goal, 1) if (cur > 70 and goal > 70) else None,
        "last_change_lbs": round(cur - prev, 1) if (cur > 70 and prev > 70) else 0.0,
        "bmi": bmi,
        "last_weigh_in": last_str,
    }


def _health_brief(c: PersonHealthCoordinator) -> str:
    mode = c.state["schedule_mode"]
    prefix = mode
    if c.has_work_calendar:
        on_duty = c.hass.states.is_state("binary_sensor.united_work_on_duty", "on")
        commute = c.hass.states.is_state("binary_sensor.united_work_commute_window", "on")
        if on_duty:
            prefix = f"{mode} (On Duty)"
        elif commute:
            prefix = f"{mode} (Commute)"
    if c.state["fasting_active"]:
        rem = c.fasting_remaining_hours
        if rem <= 0:
            return f"{prefix} • Goal Met ({c.fasting_elapsed_hours}h)"
        return f"{prefix} • {rem}h fast left -> {c.fast_goal_ready_at_str}"
    w_rem = c.eating_window_remaining_hours
    if w_rem <= 0:
        return f"{prefix} • Window Closed"
    return f"{prefix} • {w_rem}h window left -> {c.eating_window_closes_at_str}"


def _health_brief_attrs(c: PersonHealthCoordinator) -> dict[str, Any]:
    sleep_ts = float(c.state["next_sleep_ts"])
    meal_cut = (
        dt_util.as_local(datetime.fromtimestamp(sleep_ts - 7200.0, tz=timezone.utc)).strftime(
            "%a %-I:%M %p"
        )
        if sleep_ts > 0
        else "Not Set"
    )
    person_ent = c.config.get(CONF_PERSON_ENTITY) or ""
    loc = c.hass.states.get(person_ent).state if (person_ent and c.hass.states.get(person_ent)) else "unknown"
    return {
        "sex_profile": c.sex_profile,
        "location": loc,
        "effective_fast_target_h": c.effective_fasting_target_hours,
        "recommended_pre_sleep_meal_cutoff": meal_cut,
    }


CORE_SENSORS: tuple[HealthSensorDescription, ...] = (
    HealthSensorDescription(
        key="fasting_elapsed_hours",
        name="Fasting Elapsed Hours",
        icon="mdi:timer-outline",
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: c.fasting_elapsed_hours,
    ),
    HealthSensorDescription(
        key="fasting_remaining_hours",
        name="Fasting Remaining Hours",
        icon="mdi:timer-check-outline",
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: c.fasting_remaining_hours,
    ),
    HealthSensorDescription(
        key="fasting_progress_percent",
        name="Fasting Progress Percent",
        icon="mdi:percent-circle",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: c.fasting_progress_percent,
    ),
    HealthSensorDescription(
        key="eating_window_remaining_hours",
        name="Eating Window Remaining Hours",
        icon="mdi:silverware-clean",
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: c.eating_window_remaining_hours,
    ),
    HealthSensorDescription(
        key="fast_goal_ready_at",
        name="Fast Goal Ready At",
        icon="mdi:bell-check",
        value_fn=lambda c: c.fast_goal_ready_at_str,
    ),
    HealthSensorDescription(
        key="eating_window_closes_at",
        name="Eating Window Closes At",
        icon="mdi:clock-alert-outline",
        value_fn=lambda c: c.eating_window_closes_at_str,
    ),
    HealthSensorDescription(
        key="metabolic_phase",
        name="Metabolic Phase",
        icon_fn=lambda c: "mdi:fire" if c.state["fasting_active"] else "mdi:silverware-fork-knife",
        value_fn=lambda c: c.metabolic_phase,
    ),
    HealthSensorDescription(
        key="last_completed_fast",
        name="Last Completed Fast",
        icon="mdi:trophy-outline",
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: float(c.state["last_completed_fast_hours"]),
    ),
    HealthSensorDescription(
        key="fasting_streak",
        name="Fasting Streak",
        icon="mdi:fire-circle",
        native_unit_of_measurement="days",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: int(c.state["fasting_streak"]),
    ),
    HealthSensorDescription(
        key="caffeine_guidance",
        name="Caffeine Guidance",
        icon_fn=lambda c: "mdi:cup-water" if c.is_caffeine_allowed else "mdi:coffee-off-outline",
        value_fn=lambda c: c.caffeine_guidance,
        attr_fn=_cutoff_attrs,
    ),
    HealthSensorDescription(
        key="caffeine_servings",
        name="Caffeine Servings",
        icon="mdi:lightning-bolt",
        native_unit_of_measurement="servings",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: int(c.state["caffeine_servings"]),
    ),
    HealthSensorDescription(
        key="electrolyte_servings",
        name="Electrolyte Servings",
        icon="mdi:water-plus",
        native_unit_of_measurement="servings",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: int(c.state["electrolyte_servings"]),
    ),
    HealthSensorDescription(
        key="protein_snacks",
        name="Protein Snacks",
        icon="mdi:food-steak",
        native_unit_of_measurement="snacks",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: int(c.state["protein_snacks"]),
    ),
    HealthSensorDescription(
        key="calories_remaining",
        name="Calories Remaining",
        icon="mdi:calculator-variant-outline",
        native_unit_of_measurement="kcal",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: int(round(c.effective_calorie_target - float(c.state["calories_today"]))),
    ),
    HealthSensorDescription(
        key="protein_remaining",
        name="Protein Remaining",
        icon="mdi:food-steak",
        native_unit_of_measurement="g",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: int(
            round(max(float(c.state["protein_target_g"]) - float(c.state["protein_g_today"]), 0.0))
        ),
    ),
    HealthSensorDescription(
        key="hydration_percent",
        name="Hydration Percent",
        icon="mdi:water-percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: int(
            round(
                min(
                    (float(c.state["water_oz_today"]) / max(c.effective_water_target_oz, 1)) * 100.0,
                    100.0,
                )
            )
        ),
    ),
    HealthSensorDescription(
        key="estimated_bmr",
        name="Estimated BMR",
        icon="mdi:fire",
        native_unit_of_measurement="kcal",
        state_class=SensorStateClass.MEASUREMENT,
        avail_fn=lambda c: c.estimated_bmr is not None,
        value_fn=lambda c: c.estimated_bmr,
    ),
    HealthSensorDescription(
        key="estimated_tdee",
        name="Estimated TDEE",
        icon="mdi:lightning-bolt-circle",
        native_unit_of_measurement="kcal",
        state_class=SensorStateClass.MEASUREMENT,
        avail_fn=lambda c: c.estimated_tdee is not None,
        value_fn=lambda c: c.estimated_tdee,
    ),
    HealthSensorDescription(
        key="nutrition_summary",
        name="Nutrition Summary",
        icon="mdi:nutrition",
        value_fn=_nutrition_summary,
        attr_fn=_nutrition_attrs,
    ),
    HealthSensorDescription(
        key="body_weight",
        name="Body Weight",
        icon="mdi:scale-bathroom",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.POUNDS,
        state_class=SensorStateClass.MEASUREMENT,
        avail_fn=lambda c: float(c.state["weight_lbs"]) > 70.0,
        value_fn=lambda c: round(float(c.state["weight_lbs"]), 1),
        attr_fn=_weight_attrs,
    ),
    HealthSensorDescription(
        key="estimated_body_fat",
        name="Estimated Body Fat",
        icon="mdi:human",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        avail_fn=lambda c: c.estimated_body_fat_percent is not None,
        value_fn=lambda c: c.estimated_body_fat_percent,
    ),
    HealthSensorDescription(
        key="health_brief",
        name="Health Brief",
        icon="mdi:heart-pulse",
        value_fn=_health_brief,
        attr_fn=_health_brief_attrs,
    ),
)

MALE_SENSORS: tuple[HealthSensorDescription, ...] = (
    HealthSensorDescription(
        key="waist_to_height_ratio",
        name="Waist to Height Ratio",
        icon="mdi:tape-measure",
        state_class=SensorStateClass.MEASUREMENT,
        avail_fn=lambda c: c.waist_to_height_ratio is not None,
        value_fn=lambda c: c.waist_to_height_ratio,
        attr_fn=lambda c: {
            "cardiometabolic_zone": (
                "Optimal (<0.50)"
                if (c.waist_to_height_ratio or 0) < 0.50
                else ("Elevated (0.50-0.59)" if (c.waist_to_height_ratio or 0) < 0.60 else "High (>=0.60)")
            )
        },
    ),
    HealthSensorDescription(
        key="lean_body_mass",
        name="Lean Body Mass",
        icon="mdi:arm-flex",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.POUNDS,
        state_class=SensorStateClass.MEASUREMENT,
        avail_fn=lambda c: c.lean_body_mass_lbs is not None,
        value_fn=lambda c: c.lean_body_mass_lbs,
    ),
    HealthSensorDescription(
        key="recovery_readiness",
        name="Recovery Readiness",
        icon="mdi:shield-check",
        value_fn=lambda c: c.male_recovery_readiness[0],
        attr_fn=lambda c: c.male_recovery_readiness[1],
    ),
)

FEMALE_SENSORS: tuple[HealthSensorDescription, ...] = (
    HealthSensorDescription(
        key="cycle_day",
        name="Cycle Day",
        icon="mdi:calendar-today",
        native_unit_of_measurement="d",
        state_class=SensorStateClass.MEASUREMENT,
        avail_fn=lambda c: c.female_cycle_info[1] is not None,
        value_fn=lambda c: c.female_cycle_info[1],
    ),
    HealthSensorDescription(
        key="cycle_phase",
        name="Cycle Phase",
        icon="mdi:moon-waxing-crescent",
        value_fn=lambda c: c.female_cycle_info[0],
        attr_fn=lambda c: c.female_cycle_info[2],
    ),
    HealthSensorDescription(
        key="waist_to_hip_ratio",
        name="Waist to Hip Ratio",
        icon="mdi:tape-measure",
        state_class=SensorStateClass.MEASUREMENT,
        avail_fn=lambda c: c.waist_to_hip_ratio is not None,
        value_fn=lambda c: c.waist_to_hip_ratio,
        attr_fn=lambda c: {
            "target_zone": "Optimal (<0.80)" if (c.waist_to_hip_ratio or 0) < 0.80 else "Elevated (>=0.80)"
        },
    ),
)


class PersonHealthSensor(PersonHealthEntity, SensorEntity):
    """Representation of a Household Health sensor."""

    entity_description: HealthSensorDescription

    def __init__(
        self, coordinator: PersonHealthCoordinator, description: HealthSensorDescription
    ) -> None:
        """Initialize sensor."""
        super().__init__(coordinator, description.key, str(description.name))
        self.entity_description = description

    @property
    def available(self) -> bool:
        if self.entity_description.avail_fn is not None:
            return super().available and self.entity_description.avail_fn(self.coordinator)
        return super().available

    @property
    def icon(self) -> str | None:
        if self.entity_description.icon_fn is not None:
            return self.entity_description.icon_fn(self.coordinator)
        return self.entity_description.icon

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attr_fn is not None:
            return self.entity_description.attr_fn(self.coordinator)
        return None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up sensors for this Person Device based on Male vs Female profile."""
    coord: PersonHealthCoordinator = hass.data[DOMAIN][entry.entry_id]
    descriptions: list[HealthSensorDescription] = list(CORE_SENSORS)
    if coord.sex_profile == SEX_MALE:
        descriptions.extend(MALE_SENSORS)
    elif coord.sex_profile == SEX_FEMALE:
        descriptions.extend(FEMALE_SENSORS)

    async_add_entities(PersonHealthSensor(coord, desc) for desc in descriptions)
