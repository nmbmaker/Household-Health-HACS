"""Config flow for Household Health & Fasting (per-person Device setup)."""

from __future__ import annotations

from typing import Any
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
from homeassistant.util import slugify

from .const import (
    CONF_ACTIVITY_LEVEL,
    CONF_AGE_YEARS,
    CONF_DISPLAY_NAME,
    CONF_GOAL_MODE,
    CONF_HEIGHT_INCHES,
    CONF_NOTIFY_SERVICE,
    CONF_PERSON_ENTITY,
    CONF_SEX_PROFILE,
    CONF_USER_ID,
    CONF_WORK_CALENDAR,
    DOMAIN,
    SEX_FEMALE,
    SEX_MALE,
)


async def _async_build_user_choices(
    hass: HomeAssistant, exclude_keys: set[str]
) -> tuple[list[SelectOptionDict], dict[str, dict[str, str]]]:
    """Pull existing Home Assistant person.* entities and active HA Users into a dropdown."""
    options: list[SelectOptionDict] = []
    meta: dict[str, dict[str, str]] = {}
    seen_user_ids: set[str] = set()

    # 1. Pull person.* entities first (richer: has trackers + friendly_name + user_id)
    for st in hass.states.async_all("person"):
        person_ent = st.entity_id
        uid = str(st.attributes.get("user_id") or "")
        name = str(st.attributes.get("friendly_name") or person_ent.split(".")[1].title()).strip()
        unique_key = f"person:{person_ent}"
        if uid:
            seen_user_ids.add(uid)
        if unique_key in exclude_keys or (uid and f"user:{uid}" in exclude_keys):
            continue
        options.append(
            SelectOptionDict(
                value=unique_key,
                label=f"{name} ({person_ent})",
            )
        )
        meta[unique_key] = {
            CONF_PERSON_ENTITY: person_ent,
            CONF_USER_ID: uid,
            CONF_DISPLAY_NAME: name,
        }

    # 2. Also include active non-system HA auth users without a linked person.* entity
    try:
        users = await hass.auth.async_get_users()
        for u in users:
            if u.system_generated or not u.is_active or u.id in seen_user_ids:
                continue
            unique_key = f"user:{u.id}"
            if unique_key in exclude_keys:
                continue
            name = (u.name or "User").strip()
            options.append(
                SelectOptionDict(
                    value=unique_key,
                    label=f"{name} (HA User Account)",
                )
            )
            meta[unique_key] = {
                CONF_PERSON_ENTITY: "",
                CONF_USER_ID: u.id,
                CONF_DISPLAY_NAME: name,
            }
    except Exception:
        pass

    return options, meta


def _sex_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(
                    value=SEX_MALE,
                    label="Male — Shift/Circadian Recovery, Waist/BF% & Creatine",
                ),
                SelectOptionDict(
                    value=SEX_FEMALE,
                    label="Female — Cycle-Synced Fasting, 5-Phase Menstrual & Life-Stage",
                ),
            ],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


def _activity_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value="sedentary", label="Sedentary (Desk / Minimal Movement)"),
                SelectOptionDict(value="light", label="Lightly Active (1–3 Workouts or Busy Home)"),
                SelectOptionDict(value="moderate", label="Moderately Active (Hangar Floor / 3–5 Workouts)"),
                SelectOptionDict(value="very_active", label="Very Active (Heavy Physical Labor / Daily Training)"),
            ],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


def _goal_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value="fat_loss", label="Fat Loss (Auto TDEE - 500 kcal)"),
                SelectOptionDict(value="gentle_cut", label="Gentle Cut (Auto TDEE - 250 kcal)"),
                SelectOptionDict(value="maintenance", label="Maintenance (Auto TDEE)"),
                SelectOptionDict(value="lean_gain", label="Lean Gain (Auto TDEE + 250 kcal)"),
                SelectOptionDict(value="manual", label="Manual Macro Targets Only"),
            ],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


class HouseholdHealthConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow to add a Person Device to Household Health & Fasting."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize flow."""
        self._user_meta: dict[str, dict[str, str]] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return HouseholdHealthOptionsFlow(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: Pick an existing HA User/Person, Sex Health Profile, and optional Shift Calendar."""
        existing_keys = {
            entry.unique_id
            for entry in self._async_current_entries()
            if entry.unique_id
        }
        user_options, self._user_meta = await _async_build_user_choices(
            self.hass, existing_keys
        )

        errors: dict[str, str] = {}

        if user_input is not None:
            selected_key = user_input.get("selected_user", "")
            info = self._user_meta.get(selected_key)
            custom_name = str(user_input.get(CONF_DISPLAY_NAME) or "").strip()

            if info is None and not custom_name:
                errors["base"] = "no_user_selected"
            else:
                if info is not None:
                    unique_id = selected_key
                    display_name = custom_name or info[CONF_DISPLAY_NAME]
                    person_entity = info[CONF_PERSON_ENTITY]
                    user_id = info[CONF_USER_ID]
                else:
                    unique_id = f"custom:{slugify(custom_name)}"
                    display_name = custom_name
                    person_entity = ""
                    user_id = ""

                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()

                data = {
                    CONF_PERSON_ENTITY: person_entity,
                    CONF_USER_ID: user_id,
                    CONF_DISPLAY_NAME: display_name,
                    CONF_SEX_PROFILE: user_input[CONF_SEX_PROFILE],
                    CONF_WORK_CALENDAR: user_input.get(CONF_WORK_CALENDAR) or "",
                    CONF_HEIGHT_INCHES: float(user_input[CONF_HEIGHT_INCHES]),
                    CONF_AGE_YEARS: int(user_input[CONF_AGE_YEARS]),
                    CONF_ACTIVITY_LEVEL: user_input[CONF_ACTIVITY_LEVEL],
                    CONF_GOAL_MODE: user_input[CONF_GOAL_MODE],
                    CONF_NOTIFY_SERVICE: str(user_input.get(CONF_NOTIFY_SERVICE) or "auto").strip() or "auto",
                }
                return self.async_create_entry(title=display_name, data=data)

        schema_fields: dict[Any, Any] = {}
        if user_options:
            schema_fields[
                vol.Required("selected_user", default=user_options[0]["value"])
            ] = SelectSelector(
                SelectSelectorConfig(
                    options=user_options,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )
            schema_fields[vol.Optional(CONF_DISPLAY_NAME, default="")] = TextSelector()
        else:
            schema_fields[vol.Required(CONF_DISPLAY_NAME)] = TextSelector()

        schema_fields[vol.Required(CONF_SEX_PROFILE, default=SEX_MALE)] = _sex_selector()
        schema_fields[vol.Optional(CONF_WORK_CALENDAR)] = EntitySelector(
            EntitySelectorConfig(domain="calendar")
        )
        schema_fields[vol.Required(CONF_HEIGHT_INCHES, default=68.0)] = NumberSelector(
            NumberSelectorConfig(
                min=48.0,
                max=84.0,
                step=0.5,
                unit_of_measurement="in",
                mode=NumberSelectorMode.BOX,
            )
        )
        schema_fields[vol.Required(CONF_AGE_YEARS, default=35)] = NumberSelector(
            NumberSelectorConfig(
                min=16,
                max=95,
                step=1,
                unit_of_measurement="yr",
                mode=NumberSelectorMode.BOX,
            )
        )
        schema_fields[vol.Required(CONF_ACTIVITY_LEVEL, default="moderate")] = _activity_selector()
        schema_fields[vol.Required(CONF_GOAL_MODE, default="gentle_cut")] = _goal_selector()
        schema_fields[vol.Optional(CONF_NOTIFY_SERVICE, default="auto")] = TextSelector()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(schema_fields),
            errors=errors,
        )


class HouseholdHealthOptionsFlow(OptionsFlow):
    """Allow updating a person's profile, shift calendar, or BMR parameters anytime."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        """Initialize options flow."""
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage person options."""
        merged = {**self._entry.data, **self._entry.options}

        if user_input is not None:
            updated = {
                CONF_SEX_PROFILE: user_input[CONF_SEX_PROFILE],
                CONF_WORK_CALENDAR: user_input.get(CONF_WORK_CALENDAR) or "",
                CONF_HEIGHT_INCHES: float(user_input[CONF_HEIGHT_INCHES]),
                CONF_AGE_YEARS: int(user_input[CONF_AGE_YEARS]),
                CONF_ACTIVITY_LEVEL: user_input[CONF_ACTIVITY_LEVEL],
                CONF_GOAL_MODE: user_input[CONF_GOAL_MODE],
                CONF_NOTIFY_SERVICE: str(user_input.get(CONF_NOTIFY_SERVICE) or "auto").strip() or "auto",
            }
            return self.async_create_entry(title="", data=updated)

        cur_cal = merged.get(CONF_WORK_CALENDAR) or ""
        cal_key = (
            vol.Optional(CONF_WORK_CALENDAR, description={"suggested_value": cur_cal})
            if cur_cal
            else vol.Optional(CONF_WORK_CALENDAR)
        )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SEX_PROFILE, default=merged.get(CONF_SEX_PROFILE, SEX_MALE)
                ): _sex_selector(),
                cal_key: EntitySelector(EntitySelectorConfig(domain="calendar")),
                vol.Required(
                    CONF_HEIGHT_INCHES, default=float(merged.get(CONF_HEIGHT_INCHES, 68.0))
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=48.0,
                        max=84.0,
                        step=0.5,
                        unit_of_measurement="in",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_AGE_YEARS, default=int(merged.get(CONF_AGE_YEARS, 35))
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=16,
                        max=95,
                        step=1,
                        unit_of_measurement="yr",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_ACTIVITY_LEVEL,
                    default=merged.get(CONF_ACTIVITY_LEVEL, "moderate"),
                ): _activity_selector(),
                vol.Required(
                    CONF_GOAL_MODE, default=merged.get(CONF_GOAL_MODE, "gentle_cut")
                ): _goal_selector(),
                vol.Optional(
                    CONF_NOTIFY_SERVICE,
                    default=merged.get(CONF_NOTIFY_SERVICE, "auto"),
                ): TextSelector(),
            }
        )

        return self.async_show_form(step_id="init", data_schema=schema)
