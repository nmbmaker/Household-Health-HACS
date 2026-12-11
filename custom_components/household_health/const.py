"""Constants for the Household Health & Fasting integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "household_health"
STORAGE_VERSION = 1

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SWITCH,
    Platform.BUTTON,
    Platform.DATE,
    Platform.DATETIME,
]

# Config / Options keys
CONF_PERSON_ENTITY = "person_entity"
CONF_USER_ID = "user_id"
CONF_DISPLAY_NAME = "display_name"
CONF_SEX_PROFILE = "sex_profile"
CONF_WORK_CALENDAR = "work_calendar"
CONF_HEIGHT_INCHES = "height_inches"
CONF_AGE_YEARS = "age_years"
CONF_ACTIVITY_LEVEL = "activity_level"
CONF_GOAL_MODE = "goal_mode"
CONF_NOTIFY_SERVICE = "notify_service"

SEX_MALE = "male"
SEX_FEMALE = "female"

ACTIVITY_MULTIPLIERS: dict[str, float] = {
    "sedentary": 1.2,
    "light": 1.375,
    "moderate": 1.55,
    "very_active": 1.725,
}

GOAL_CALORIE_OFFSETS: dict[str, int] = {
    "fat_loss": -500,
    "gentle_cut": -250,
    "maintenance": 0,
    "lean_gain": 250,
    "manual": 0,
}

# Shift Modes (when work_calendar is configured)
SHIFT_MODES: list[str] = [
    "Night Shift",
    "Double Shift",
    "Transition Flip",
    "Day / Training Shift",
    "Day Off",
]

SHIFT_PRESETS: dict[str, tuple[float, float, str]] = {
    "Night Shift": (15.0, 9.0, "08:15"),
    "Double Shift": (12.5, 11.5, "08:15"),
    "Transition Flip": (13.0, 7.5, "22:30"),
    "Day / Training Shift": (15.0, 9.0, "22:30"),
    "Day Off": (16.0, 8.0, "22:30"),
}

# Routine Modes (when no work_calendar is configured)
ROUTINE_MODES: list[str] = [
    "Standard 16:8",
    "Gentle 14:10",
    "Circadian 13:11",
    "Extended 18:6",
    "Flexible 12:12",
]

ROUTINE_PRESETS: dict[str, tuple[float, float]] = {
    "Standard 16:8": (16.0, 8.0),
    "Gentle 14:10": (14.0, 10.0),
    "Circadian 13:11": (13.0, 11.0),
    "Extended 18:6": (18.0, 6.0),
    "Flexible 12:12": (12.0, 12.0),
}

# Female-specific options
FEMALE_LIFE_STAGES: list[str] = [
    "Cycle-Synced Fasting",
    "Regular Cycle (Fixed Fasting)",
    "Perimenopause / Irregular",
    "Pregnancy (Fasting Paused)",
    "Postpartum / Nursing (Fasting Paused)",
]

FEMALE_SYMPTOMS: list[str] = [
    "None",
    "High Energy",
    "Mild Fatigue",
    "Cramps",
    "Bloating",
    "Headache",
    "Cravings",
    "Sleep Disruption",
]

# Custom domain services
SERVICE_LOG_INTAKE = "log_intake"
SERVICE_START_FAST = "start_fast"
SERVICE_BREAK_FAST = "break_fast"
SERVICE_TOGGLE_FAST = "toggle_fast"
SERVICE_RESET_CYCLE = "reset_cycle"
