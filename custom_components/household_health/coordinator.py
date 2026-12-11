"""Per-person coordinator, persistent storage, shift calendar sync, and male/female health math."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import logging
import math
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util, slugify

from .const import (
    ACTIVITY_MULTIPLIERS,
    CONF_ACTIVITY_LEVEL,
    CONF_AGE_YEARS,
    CONF_DISPLAY_NAME,
    CONF_GOAL_MODE,
    CONF_HEIGHT_INCHES,
    CONF_NOTIFY_SERVICE,
    CONF_PERSON_ENTITY,
    CONF_SEX_PROFILE,
    CONF_WORK_CALENDAR,
    DOMAIN,
    FEMALE_LIFE_STAGES,
    FEMALE_SYMPTOMS,
    GOAL_CALORIE_OFFSETS,
    ROUTINE_MODES,
    ROUTINE_PRESETS,
    SEX_FEMALE,
    SEX_MALE,
    SHIFT_MODES,
    SHIFT_PRESETS,
    STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)


class PersonHealthCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Manage state, persistence, shift sync, notifications, and sex-specific health logic for one person."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize person health coordinator."""
        self.entry = entry
        cfg = self.config
        self.person_name: str = cfg[CONF_DISPLAY_NAME]
        self.person_slug: str = slugify(self.person_name)
        self.sex_profile: str = cfg.get(CONF_SEX_PROFILE, SEX_MALE)

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{self.person_slug}",
            update_interval=timedelta(minutes=1),
        )

        self._store = Store[dict[str, Any]](
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.state: dict[str, Any] = {}
        self._loaded = False
        self._last_cal_sync_ts: float = 0.0
        self._unsub_listeners: list[Any] = []

        # Alert edge latches so notifications only fire once per crossing
        self._goal_alert_sent = False
        self._window_soon_sent = False
        self._window_closed_sent = False
        self._prev_caffeine_allowed: bool | None = None

    @property
    def config(self) -> dict[str, Any]:
        """Return merged entry data + options."""
        return {**self.entry.data, **self.entry.options}

    @property
    def has_work_calendar(self) -> bool:
        """Return True if a work shift calendar is attached to this person."""
        return bool(self.config.get(CONF_WORK_CALENDAR))

    def _default_state(self) -> dict[str, Any]:
        """Build initial defaults tailored to Male vs Female and Shift vs Daytime routine."""
        is_male = self.sex_profile == SEX_MALE
        has_cal = self.has_work_calendar
        now_local = dt_util.now()
        tonight_bed = now_local.replace(hour=22, minute=30, second=0, microsecond=0)
        if now_local >= tonight_bed:
            tonight_bed += timedelta(days=1)

        return {
            # Fasting & Window
            "fasting_active": False,
            "schedule_mode": "Night Shift" if has_cal else "Standard 16:8",
            "auto_shift_sync": bool(has_cal),
            "fasting_target_hours": 15.0 if has_cal else 16.0,
            "eating_window_hours": 9.0 if has_cal else 8.0,
            "base_fasting_target_hours": 16.0,
            "fast_started_ts": 0.0,
            "window_opened_ts": 0.0,
            "next_sleep_ts": tonight_bed.timestamp(),
            "last_auto_sleep_ts": 0.0,
            "wake_cycle_anchor_ts": 0.0,
            "post_shift_sleep_delay_min": 45.0,
            "last_completed_fast_hours": 0.0,
            "fasting_streak": 0,
            # Caffeine & Hydration
            "caffeine_cutoff_hours": 6.0,
            "max_caffeine_servings": 3,
            "caffeine_servings": 0,
            "electrolyte_servings": 0,
            "protein_snacks": 0,
            "water_oz_today": 0.0,
            "water_target_oz": 100.0 if is_male else 80.0,
            # Macros & Nutrition
            "calories_today": 0.0,
            "calorie_target": 2200.0 if is_male else 1750.0,
            "protein_g_today": 0.0,
            "protein_target_g": 170.0 if is_male else 120.0,
            "carbs_g_today": 0.0,
            "carb_limit_g": 180.0 if is_male else 150.0,
            "fiber_g_today": 0.0,
            "fiber_target_g": 38.0 if is_male else 25.0,
            "yesterday_calories": 0.0,
            "yesterday_protein_g": 0.0,
            "yesterday_water_oz": 0.0,
            # Body Weight, Sleep & Habits
            "weight_lbs": 0.0,
            "goal_weight_lbs": 0.0,
            "prev_weight_lbs": 0.0,
            "last_weigh_in_ts": 0.0,
            "sleep_hours_logged": 0.0,
            "vitamins_taken": False,
            "workout_completed": False,
            "phone_alerts_enabled": True,
            # Shared / Sex-specific body tape measurements
            "waist_inches": 0.0,
            "neck_inches": 0.0,
            "hip_inches": 0.0,
            # Male-specific
            "creatine_taken": False,
            # Female-specific
            "female_life_stage": "Cycle-Synced Fasting",
            "last_period_iso": "",
            "cycle_length_days": 28,
            "period_duration_days": 5,
            "cycle_symptom": "None",
            "iron_or_prenatal_taken": False,
        }

    async def async_setup(self) -> None:
        """Load persisted state and attach mobile notification & 04:00 AM listeners."""
        stored = await self._store.async_load()
        defaults = self._default_state()
        if isinstance(stored, dict):
            defaults.update(stored)
        self.state = defaults
        self._loaded = True

        # Reconcile mode list if work_calendar was added/removed in Options
        valid_modes = SHIFT_MODES if self.has_work_calendar else ROUTINE_MODES
        if self.state["schedule_mode"] not in valid_modes:
            self.state["schedule_mode"] = valid_modes[0]

        # Initialize alert latches so a restart doesn't re-fire already-passed alerts
        self._goal_alert_sent = self.is_fasting_goal_met
        w_rem = self.eating_window_remaining_hours
        if not self.state["fasting_active"] and self.state["window_opened_ts"] > 0:
            self._window_soon_sent = w_rem < 0.5
            self._window_closed_sent = w_rem <= 0.01
        self._prev_caffeine_allowed = self.is_caffeine_allowed

        self._unsub_listeners.append(
            self.hass.bus.async_listen(
                "mobile_app_notification_action", self._async_handle_mobile_action
            )
        )
        self._unsub_listeners.append(
            async_track_time_change(
                self.hass, self._async_handle_morning_rollover, hour=4, minute=0, second=0
            )
        )

    async def async_shutdown_listeners(self) -> None:
        """Clean up event listeners on unload."""
        while self._unsub_listeners:
            unsub = self._unsub_listeners.pop()
            unsub()

    @callback
    def async_save(self) -> None:
        """Schedule debounced save to .storage and push update to all entities."""
        self._store.async_delay_save(lambda: dict(self.state), 1.0)
        self.async_set_updated_data(self.state)

    # --------------------------------------------------------------------------
    # Computed Properties (Fasting, Caffeine, BMR/TDEE, Male & Female Health)
    # --------------------------------------------------------------------------
    @property
    def fasting_elapsed_hours(self) -> float:
        if not self.state["fasting_active"] or self.state["fast_started_ts"] <= 0:
            return 0.0
        now_ts = dt_util.utcnow().timestamp()
        return round(max((now_ts - self.state["fast_started_ts"]) / 3600.0, 0.0), 2)

    def _female_target_for_phase(self, phase: str, c_day: int | None) -> float:
        base = float(self.state["fasting_target_hours"])
        stage = self.state.get("female_life_stage", "Cycle-Synced Fasting")
        if "Fasting Paused" in stage:
            return 12.0
        if stage == "Cycle-Synced Fasting" and c_day is not None:
            if phase == "Menstrual" and c_day <= 2:
                return min(base, 13.0)
            if phase == "Menstrual":
                return min(base, 14.0)
            if phase == "Early Luteal":
                return min(base, 14.0)
            if phase.startswith("Late Luteal"):
                return min(base, 13.0)
        return base

    @property
    def effective_fasting_target_hours(self) -> float:
        """Return active fasting target, applying Female Cycle-Synced adjustments when active."""
        if self.sex_profile != SEX_FEMALE:
            return float(self.state["fasting_target_hours"])
        phase, c_day, _ = self.female_cycle_info
        return self._female_target_for_phase(phase, c_day)

    @property
    def fasting_remaining_hours(self) -> float:
        if not self.state["fasting_active"]:
            return 0.0
        return round(
            max(self.effective_fasting_target_hours - self.fasting_elapsed_hours, 0.0), 2
        )

    @property
    def fasting_progress_percent(self) -> int:
        if not self.state["fasting_active"]:
            return 0
        target = max(self.effective_fasting_target_hours, 1.0)
        return int(round(min((self.fasting_elapsed_hours / target) * 100.0, 100.0)))

    @property
    def is_fasting_goal_met(self) -> bool:
        if self.sex_profile == SEX_FEMALE and "Fasting Paused" in self.state.get(
            "female_life_stage", ""
        ):
            return False
        return (
            bool(self.state["fasting_active"])
            and self.fasting_elapsed_hours >= self.effective_fasting_target_hours
        )

    @property
    def eating_window_remaining_hours(self) -> float:
        if self.state["fasting_active"]:
            return 0.0
        opened = float(self.state["window_opened_ts"])
        win = float(self.state["eating_window_hours"])
        if opened <= 0:
            return round(win, 2)
        closes_ts = opened + (win * 3600.0)
        return round(max((closes_ts - dt_util.utcnow().timestamp()) / 3600.0, 0.0), 2)

    @property
    def fast_goal_ready_at_str(self) -> str:
        if not self.state["fasting_active"] or self.state["fast_started_ts"] <= 0:
            return "Eating Window Open"
        goal_ts = self.state["fast_started_ts"] + (
            self.effective_fasting_target_hours * 3600.0
        )
        local_dt = dt_util.as_local(datetime.fromtimestamp(goal_ts, tz=timezone.utc))
        return local_dt.strftime("%a %-I:%M %p")

    @property
    def eating_window_closes_at_str(self) -> str:
        if self.state["fasting_active"] or self.state["window_opened_ts"] <= 0:
            return "Currently Fasting"
        closes_ts = self.state["window_opened_ts"] + (
            float(self.state["eating_window_hours"]) * 3600.0
        )
        local_dt = dt_util.as_local(datetime.fromtimestamp(closes_ts, tz=timezone.utc))
        return local_dt.strftime("%a %-I:%M %p")

    @property
    def metabolic_phase(self) -> str:
        if self.sex_profile == SEX_FEMALE and "Fasting Paused" in self.state.get(
            "female_life_stage", ""
        ):
            return "Consistent Fueling (Life-Stage Mode)"
        if not self.state["fasting_active"]:
            return "Fueling Window"
        h = self.fasting_elapsed_hours
        if h < 4:
            return "Digestion & Glycogen Storage (0-4h)"
        if h < 8:
            return "Blood Sugar Settling (4-8h)"
        if h < 12:
            return "Glycogen Depletion (8-12h)"
        if h < 16:
            return "Fat Oxidation Ramp-Up (12-16h)"
        return "Deep Fat Burn (16h+)"

    @property
    def hours_to_sleep(self) -> float | None:
        sleep_ts = float(self.state["next_sleep_ts"])
        if sleep_ts <= 0:
            return None
        return (sleep_ts - dt_util.utcnow().timestamp()) / 3600.0

    @property
    def is_caffeine_allowed(self) -> bool:
        hrs = self.hours_to_sleep
        if hrs is None:
            return False
        cutoff = float(self.state["caffeine_cutoff_hours"])
        max_s = int(self.state["max_caffeine_servings"])
        used = int(self.state["caffeine_servings"])
        return hrs >= cutoff and used < max_s

    @property
    def caffeine_guidance(self) -> str:
        hrs = self.hours_to_sleep
        cutoff = float(self.state["caffeine_cutoff_hours"])
        max_s = int(self.state["max_caffeine_servings"])
        used = int(self.state["caffeine_servings"])
        if hrs is None:
            return "Set Planned Sleep Time"
        if hrs <= 0:
            return "Past Sleep Target - Zero-Caf Electrolytes Only"
        if hrs < cutoff:
            return f"Cutoff Active ({hrs:.1f}h to sleep) - Zero-Caf Only"
        if used >= max_s:
            return f"Cap Reached ({used}/{max_s}) - Zero-Caf Only"
        return f"Clear for Caffeine ({hrs:.1f}h to sleep, {used}/{max_s})"

    @property
    def estimated_bmr(self) -> int | None:
        """Mifflin-St Jeor Male (+5) vs Female (-161) BMR."""
        w_lbs = float(self.state["weight_lbs"])
        if w_lbs <= 70:
            return None
        cfg = self.config
        h_in = float(cfg.get(CONF_HEIGHT_INCHES, 68.0))
        age = int(cfg.get(CONF_AGE_YEARS, 35))
        w_kg = w_lbs * 0.45359237
        h_cm = h_in * 2.54
        sex_const = 5.0 if self.sex_profile == SEX_MALE else -161.0
        return int(round((10.0 * w_kg) + (6.25 * h_cm) - (5.0 * age) + sex_const))

    @property
    def estimated_tdee(self) -> int | None:
        """Total Daily Energy Expenditure factoring sex, shift load, and female cycle/life stage."""
        bmr = self.estimated_bmr
        if bmr is None:
            return None
        act_key = self.config.get(CONF_ACTIVITY_LEVEL, "moderate")
        mult = ACTIVITY_MULTIPLIERS.get(act_key, 1.55)
        if self.state.get("schedule_mode") == "Double Shift":
            mult += 0.10
        tdee = float(bmr) * mult
        if self.sex_profile == SEX_FEMALE:
            stage = self.state.get("female_life_stage", "Cycle-Synced Fasting")
            if "Pregnancy" in stage:
                tdee += 300.0
            elif "Nursing" in stage:
                tdee += 450.0
            elif stage == "Cycle-Synced Fasting" and self.state.get("last_period_iso"):
                phase, _, _ = self.female_cycle_info
                if phase.startswith("Late Luteal"):
                    tdee += 120.0
        return int(round(tdee))

    @property
    def effective_calorie_target(self) -> int:
        goal_mode = self.config.get(CONF_GOAL_MODE, "manual")
        tdee = self.estimated_tdee
        if goal_mode != "manual" and tdee is not None:
            offset = GOAL_CALORIE_OFFSETS.get(goal_mode, 0)
            floor = 1500 if self.sex_profile == SEX_MALE else 1200
            return max(tdee + offset, floor)
        base_t = int(round(float(self.state["calorie_target"])))
        if self.sex_profile == SEX_FEMALE:
            stage = self.state.get("female_life_stage", "")
            if "Nursing" in stage:
                return base_t + 400
            if "Pregnancy" in stage:
                return base_t + 300
            if (
                stage == "Cycle-Synced Fasting"
                and self.state.get("last_period_iso")
                and self.female_cycle_info[0].startswith("Late Luteal")
            ):
                return base_t + 120
        return base_t

    @property
    def effective_water_target_oz(self) -> int:
        base_w = int(round(float(self.state["water_target_oz"])))
        if self.sex_profile == SEX_FEMALE and "Nursing" in self.state.get(
            "female_life_stage", ""
        ):
            return base_w + 24
        return base_w

    # --- Male-Specific Health Metrics ---
    @property
    def waist_to_height_ratio(self) -> float | None:
        waist = float(self.state.get("waist_inches", 0.0))
        h_in = float(self.config.get(CONF_HEIGHT_INCHES, 68.0))
        if waist <= 15.0 or h_in <= 40.0:
            return None
        return round(waist / h_in, 3)

    @property
    def estimated_body_fat_percent(self) -> float | None:
        """US Navy Circumference Body-Fat % (distinct Male vs Female equations)."""
        waist = float(self.state.get("waist_inches", 0.0))
        neck = float(self.state.get("neck_inches", 0.0))
        h_in = float(self.config.get(CONF_HEIGHT_INCHES, 68.0))
        if waist <= 15.0 or neck <= 8.0 or h_in <= 40.0:
            return None
        if self.sex_profile == SEX_MALE:
            diff = waist - neck
            if diff <= 2.0:
                return None
            bf = (
                86.010 * math.log10(diff)
                - 70.041 * math.log10(h_in)
                + 36.76
            )
            return round(min(max(bf, 3.0), 60.0), 1)
        # Female US Navy equation uses waist + hip - neck
        hip = float(self.state.get("hip_inches", 0.0))
        if hip <= 20.0:
            return None
        span = waist + hip - neck
        if span <= 10.0:
            return None
        bf = (
            163.205 * math.log10(span)
            - 97.684 * math.log10(h_in)
            - 78.387
        )
        return round(min(max(bf, 8.0), 65.0), 1)

    @property
    def lean_body_mass_lbs(self) -> float | None:
        w_lbs = float(self.state.get("weight_lbs", 0.0))
        bf = self.estimated_body_fat_percent
        if w_lbs <= 70.0 or bf is None:
            return None
        return round(w_lbs * (1.0 - (bf / 100.0)), 1)

    @property
    def waist_to_hip_ratio(self) -> float | None:
        waist = float(self.state.get("waist_inches", 0.0))
        hip = float(self.state.get("hip_inches", 0.0))
        if waist <= 15.0 or hip <= 20.0:
            return None
        return round(waist / hip, 2)

    @property
    def male_recovery_readiness(self) -> tuple[str, dict[str, Any]]:
        """Evaluate circadian/hormonal recovery readiness for male shift & training load."""
        score = 100
        notes: list[str] = []
        sleep_h = float(self.state.get("sleep_hours_logged", 0.0))
        if sleep_h > 0:
            if sleep_h < 6.0:
                score -= 30
                notes.append("Sleep <6h (prioritize recovery & creatine)")
            elif sleep_h < 7.0:
                score -= 15
                notes.append("Moderate sleep debt")
        mode = self.state.get("schedule_mode", "")
        if mode == "Double Shift":
            score -= 15
            notes.append("Double-shift load")
        elif mode == "Transition Flip":
            score -= 10
            notes.append("Circadian flip day")
        wat_pct = (
            float(self.state["water_oz_today"])
            / max(float(self.effective_water_target_oz), 1.0)
        ) * 100.0
        if wat_pct < 40.0 and dt_util.now().hour >= 14:
            score -= 10
            notes.append("Hydration lagging")
        if not self.state.get("creatine_taken"):
            notes.append("5g Creatine pending")

        status = (
            "Optimal Readiness"
            if score >= 80
            else ("Moderate Readiness" if score >= 60 else "Recovery Focus")
        )
        goal_w = float(self.state.get("goal_weight_lbs") or self.state.get("weight_lbs") or 180.0)
        attrs = {
            "readiness_score": max(score, 0),
            "recommended_protein_floor_g": int(round(max(goal_w * 0.85, 130.0))),
            "creatine_logged": bool(self.state.get("creatine_taken")),
            "coaching_notes": " • ".join(notes) if notes else "Sleep, hydration & recovery on track",
        }
        return status, attrs

    # --- Female-Specific Cycle & Life-Stage Engine ---
    @property
    def female_cycle_info(self) -> tuple[str, int | None, dict[str, Any]]:
        """Return (phase_name, cycle_day, rich_attributes) for female health tracking."""
        stage = self.state.get("female_life_stage", "Cycle-Synced Fasting")
        if "Pregnancy" in stage:
            return (
                "Pregnancy Support Mode",
                None,
                {
                    "fasting_recommendation": "Extended fasting paused — prioritize steady meals & protein",
                    "nutrition_focus": "Prenatal folate, iron, choline, DHA & steady hydration",
                    "training_focus": "Pelvic-floor & trimester-appropriate strength/mobility",
                    "next_period_estimated": "Paused",
                },
            )
        if "Nursing" in stage:
            return (
                "Postpartum / Lactation Mode",
                None,
                {
                    "fasting_recommendation": "Extended fasting paused (+400 kcal & +24 oz hydration buffer)",
                    "nutrition_focus": "High hydration, electrolytes, protein, calcium & iron replenishment",
                    "training_focus": "Gradual core/pelvic recovery & low-cortisol movement",
                    "next_period_estimated": "Paused / Variable",
                },
            )
        if "Perimenopause" in stage and not self.state.get("last_period_iso"):
            return (
                "Perimenopause Optimization",
                None,
                {
                    "fasting_recommendation": "14:10 to 16:8 overnight fast; avoid late-night meals",
                    "nutrition_focus": "30-35g protein per meal (leucine threshold), 25g+ fiber, magnesium",
                    "training_focus": "Heavy resistance training + Zone 2 cardio for lean mass & bone density",
                    "next_period_estimated": "Variable",
                },
            )

        iso_str = str(self.state.get("last_period_iso") or "").strip()
        if not iso_str:
            return (
                "Set Last Period Start Date",
                None,
                {
                    "fasting_recommendation": "Pick Last Period Start Date (or tap Log Period Day 1 Today)",
                    "nutrition_focus": "Balanced protein, fiber & hydration",
                    "training_focus": "All training intensities",
                    "next_period_estimated": "Not Set",
                },
            )

        try:
            start_d = date.fromisoformat(iso_str)
        except ValueError:
            return ("Set Last Period Start Date", None, {})

        today_d = dt_util.now().date()
        days_since = (today_d - start_d).days
        cycle_day = max(days_since + 1, 1)
        cycle_len = max(int(self.state.get("cycle_length_days", 28)), 21)
        period_dur = max(int(self.state.get("period_duration_days", 5)), 2)
        ovulation_day = max(period_dur + 3, cycle_len - 14)

        next_d = start_d + timedelta(days=cycle_len)
        days_until_next = (next_d - today_d).days

        if cycle_day <= period_dur:
            phase = "Menstrual"
            fast_rec = "Gentle 13h–14h fast (Days 1–2); ramp up as energy returns"
            nut_rec = "Iron-rich protein (red meat/spinach + Vit C), magnesium, omega-3 & warm fluids"
            trn_rec = "Walking, mobility & light-to-moderate strength based on energy"
        elif cycle_day <= (ovulation_day - 2):
            phase = "Follicular"
            fast_rec = "Optimal window for full 16h+ fasts (high insulin sensitivity)"
            nut_rec = "Lean protein, cruciferous veggies & fermented foods for estrogen metabolism"
            trn_rec = "High strength adaptation — progressive overload & intervals"
        elif cycle_day <= (ovulation_day + 1):
            phase = "Ovulatory Window"
            fast_rec = "15h–16h fast; keep hydration & electrolytes high"
            nut_rec = "High protein, antioxidants, fiber & extra electrolytes"
            trn_rec = "Peak power & strength window (mind joint warm-ups)"
        elif cycle_day <= (cycle_len - 7):
            phase = "Early Luteal"
            fast_rec = "Moderate 14h fast; steady meal protein to curb cravings"
            nut_rec = "30g+ protein per meal, B-vitamins & slow-digesting carbs"
            trn_rec = "Steady strength & Zone 2 endurance"
        else:
            phase = "Late Luteal" if cycle_day <= cycle_len else "Late Luteal (Period Due)"
            fast_rec = "Gentle 13h overnight fast (+120 kcal buffer) to keep cortisol low & protect sleep"
            nut_rec = "Magnesium, complex carbs (sweet potato/oats), protein & sodium/potassium balance"
            trn_rec = "Deload / moderate hypertrophy, Pilates, walks & extra sleep recovery"

        return (
            phase,
            cycle_day,
            {
                "cycle_day": cycle_day,
                "cycle_length_days": cycle_len,
                "effective_fast_target_h": self._female_target_for_phase(phase, cycle_day),
                "fasting_recommendation": fast_rec,
                "nutrition_focus": nut_rec,
                "training_focus": trn_rec,
                "symptom_logged": self.state.get("cycle_symptom", "None"),
                "next_period_estimated": next_d.strftime("%b %-d"),
                "days_until_next_period": days_until_next,
            },
        )

    # --------------------------------------------------------------------------
    # Actions & Mutators
    # --------------------------------------------------------------------------
    async def async_start_fast(self, backdate_minutes: float = 0.0) -> None:
        offset_s = float(backdate_minutes) * 60.0
        now_ts = dt_util.utcnow().timestamp()
        if self.state["fasting_active"] and offset_s > 0 and self.state["fast_started_ts"] > 0:
            self.state["fast_started_ts"] -= offset_s
        else:
            self.state["fast_started_ts"] = now_ts - offset_s
            self.state["fasting_active"] = True
            self._goal_alert_sent = False
        self.async_save()

    async def async_break_fast(self, backdate_minutes: float = 0.0) -> None:
        offset_s = float(backdate_minutes) * 60.0
        offset_h = float(backdate_minutes) / 60.0
        now_ts = dt_util.utcnow().timestamp()

        if not self.state["fasting_active"] and offset_s > 0 and self.state["window_opened_ts"] > 0:
            self.state["window_opened_ts"] -= offset_s
        else:
            elapsed = max(self.fasting_elapsed_hours - offset_h, 0.0)
            if self.state["fasting_active"] and elapsed >= 8.0:
                self.state["last_completed_fast_hours"] = round(min(elapsed, 72.0), 2)
                if elapsed >= (self.effective_fasting_target_hours * 0.9):
                    self.state["fasting_streak"] = int(self.state["fasting_streak"]) + 1
                else:
                    self.state["fasting_streak"] = 0
            self.state["window_opened_ts"] = now_ts - offset_s
            self.state["fasting_active"] = False
            self._window_soon_sent = False
            self._window_closed_sent = False
        self.async_save()

    async def async_toggle_fast(self) -> None:
        if self.state["fasting_active"]:
            await self.async_break_fast(0.0)
        else:
            await self.async_start_fast(0.0)

    async def async_backdate_active_phase(self, minutes: float = 30.0) -> None:
        if self.state["fasting_active"]:
            await self.async_start_fast(minutes)
        else:
            await self.async_break_fast(minutes)

    async def async_extend_window(self, hours: float = 1.0) -> None:
        cur = float(self.state["eating_window_hours"])
        self.state["eating_window_hours"] = round(min(cur + hours, 14.0), 1)
        self._window_soon_sent = False
        self._window_closed_sent = False
        self.async_save()

    async def async_select_schedule_mode(
        self, mode: str, from_auto_sync: bool = False
    ) -> None:
        self.state["schedule_mode"] = mode
        if self.has_work_calendar and mode in SHIFT_PRESETS:
            fast_h, win_h, fallback_hm = SHIFT_PRESETS[mode]
            self.state["fasting_target_hours"] = fast_h
            self.state["eating_window_hours"] = win_h
            if not from_auto_sync and (
                not self.state["auto_shift_sync"] or self.state["next_sleep_ts"] <= 0
            ):
                self.state["next_sleep_ts"] = self._next_occurrence_ts(fallback_hm)
        elif mode in ROUTINE_PRESETS:
            fast_h, win_h = ROUTINE_PRESETS[mode]
            self.state["fasting_target_hours"] = fast_h
            self.state["eating_window_hours"] = win_h
        self.async_save()

    async def async_set_weight(self, new_lbs: float) -> None:
        old_lbs = float(self.state.get("weight_lbs", 0.0))
        if old_lbs > 70.0 and abs(new_lbs - old_lbs) >= 0.1:
            self.state["prev_weight_lbs"] = round(old_lbs, 1)
        self.state["weight_lbs"] = round(new_lbs, 1)
        if new_lbs > 70.0:
            self.state["last_weigh_in_ts"] = dt_util.utcnow().timestamp()
        self.async_save()

    async def async_log_period_today(self) -> None:
        today_d = dt_util.now().date()
        prev_iso = str(self.state.get("last_period_iso") or "").strip()
        if prev_iso:
            try:
                prev_d = date.fromisoformat(prev_iso)
                span = (today_d - prev_d).days
                if 21 <= span <= 42:
                    old_avg = int(self.state.get("cycle_length_days", 28))
                    self.state["cycle_length_days"] = int(round((old_avg + span) / 2.0))
            except ValueError:
                pass
        self.state["last_period_iso"] = today_d.isoformat()
        self.async_save()

    async def async_log_intake(
        self,
        calories: float = 0.0,
        protein_g: float = 0.0,
        carbs_g: float = 0.0,
        fiber_g: float = 0.0,
        water_oz: float = 0.0,
        caffeine_servings: int = 0,
        electrolyte_servings: int = 0,
        protein_snacks: int = 0,
    ) -> None:
        if calories > 0:
            self.state["calories_today"] = round(
                min(float(self.state["calories_today"]) + calories, 8000.0), 0
            )
        if protein_g > 0:
            self.state["protein_g_today"] = round(
                min(float(self.state["protein_g_today"]) + protein_g, 500.0), 0
            )
        if carbs_g > 0:
            self.state["carbs_g_today"] = round(
                min(float(self.state["carbs_g_today"]) + carbs_g, 800.0), 0
            )
        if fiber_g > 0:
            self.state["fiber_g_today"] = round(
                min(float(self.state["fiber_g_today"]) + fiber_g, 150.0), 0
            )
        if water_oz > 0:
            self.state["water_oz_today"] = round(
                min(float(self.state["water_oz_today"]) + water_oz, 300.0), 0
            )
        if caffeine_servings > 0:
            was_allowed = self.is_caffeine_allowed
            self.state["caffeine_servings"] = int(self.state["caffeine_servings"]) + caffeine_servings
            if not was_allowed:
                await self.async_send_mobile_alert(
                    title="Caffeine Cutoff Reminder",
                    message=f"Logged serving #{self.state['caffeine_servings']}, but {self.caffeine_guidance}.",
                    tag="caffeine_warn",
                )
        if electrolyte_servings > 0:
            self.state["electrolyte_servings"] = (
                int(self.state["electrolyte_servings"]) + electrolyte_servings
            )
        if protein_snacks > 0:
            self.state["protein_snacks"] = int(self.state["protein_snacks"]) + protein_snacks

        caloric = calories > 0 or protein_g > 0 or carbs_g > 0 or protein_snacks > 0
        if caloric and self.state["fasting_active"]:
            p_up = self.person_slug.upper()
            await self.async_send_mobile_alert(
                title="Food Logged While Fasting",
                message=f"Fast is at {self.fasting_elapsed_hours}h. Tap below if this opens your eating window.",
                tag="snack_fast_check",
                actions=[{"action": f"{p_up}_BREAK_FAST_NOW", "title": "Open Eating Window"}],
            )
        self.async_save()

    async def async_reset_cycle(self) -> None:
        """Snapshot yesterday's totals and zero out daily/wake-cycle intake & habit toggles."""
        cal = float(self.state["calories_today"])
        pro = float(self.state["protein_g_today"])
        wat = float(self.state["water_oz_today"])
        if cal > 0 or pro > 0 or wat > 0:
            self.state["yesterday_calories"] = round(cal, 0)
            self.state["yesterday_protein_g"] = round(pro, 0)
            self.state["yesterday_water_oz"] = round(wat, 0)

        self.state["calories_today"] = 0.0
        self.state["protein_g_today"] = 0.0
        self.state["carbs_g_today"] = 0.0
        self.state["fiber_g_today"] = 0.0
        self.state["water_oz_today"] = 0.0
        self.state["caffeine_servings"] = 0
        self.state["electrolyte_servings"] = 0
        self.state["protein_snacks"] = 0
        self.state["vitamins_taken"] = False
        self.state["workout_completed"] = False
        self.state["creatine_taken"] = False
        self.state["iron_or_prenatal_taken"] = False
        self.state["cycle_symptom"] = "None"
        self.async_save()

    # --------------------------------------------------------------------------
    # Background Update Loop, Work Shift Calendar Sync & Isolated Mobile Alerts
    # --------------------------------------------------------------------------
    def _next_occurrence_ts(self, hm: str) -> float:
        h, m = (int(x) for x in hm.split(":"))
        now_loc = dt_util.now()
        target = now_loc.replace(hour=h, minute=m, second=0, microsecond=0)
        if now_loc >= target:
            target += timedelta(days=1)
        return target.timestamp()

    async def _async_handle_morning_rollover(self, _now: datetime) -> None:
        """04:00 AM daily rollover for daytime schedules (or when shift auto-sync is off)."""
        if self.has_work_calendar and self.state.get("auto_shift_sync", True):
            return
        await self.async_reset_cycle()
        sleep_ts = float(self.state.get("next_sleep_ts", 0.0))
        if sleep_ts > 0:
            loc = dt_util.as_local(datetime.fromtimestamp(sleep_ts, tz=timezone.utc))
            hm = f"{loc.hour:02d}:{loc.minute:02d}"
        else:
            hm = "22:30"
        self.state["next_sleep_ts"] = self._next_occurrence_ts(hm)
        self.async_save()

    async def _async_update_data(self) -> dict[str, Any]:
        """Run every 60s: sync work shift calendar (every 10m) and evaluate alert transitions."""
        if not self._loaded:
            return self.state

        now_ts = dt_util.utcnow().timestamp()
        if (
            self.has_work_calendar
            and self.state.get("auto_shift_sync", True)
            and (now_ts - self._last_cal_sync_ts) >= 600.0
        ):
            await self._async_sync_work_calendar(now_ts)

        await self._async_evaluate_lifecycle_alerts()
        return self.state

    async def _async_sync_work_calendar(self, now_ts: float) -> None:
        """Read work shifts (e.g., calendar.united_work), merge contiguous OT, and sync mode & sleep."""
        cal_entity = self.config.get(CONF_WORK_CALENDAR)
        if not cal_entity or self.hass.states.get(cal_entity) is None:
            return

        now_loc = dt_util.now()
        try:
            resp = await self.hass.services.async_call(
                "calendar",
                "get_events",
                {
                    "entity_id": cal_entity,
                    "start_date_time": (now_loc - timedelta(hours=18)).isoformat(),
                    "end_date_time": (now_loc + timedelta(hours=48)).isoformat(),
                },
                blocking=True,
                return_response=True,
            )
        except Exception as err:
            _LOGGER.debug("Calendar sync deferred for %s: %s", cal_entity, err)
            return

        self._last_cal_sync_ts = now_ts
        if not isinstance(resp, dict) or cal_entity not in resp:
            return

        raw_events = resp.get(cal_entity, {}).get("events", [])
        off_words = ("off", "rdo", "vacation", "vac ", "sick", "pto", "holiday", "cancel")
        items: list[tuple[float, float, str]] = []
        for ev in raw_events:
            s_str = str(ev.get("start") or "")
            e_str = str(ev.get("end") or "")
            summ = str(ev.get("summary") or "Shift")
            if "T" not in s_str or "T" not in e_str:
                continue
            if any(w in summ.lower() for w in off_words):
                continue
            s_dt = dt_util.parse_datetime(s_str)
            e_dt = dt_util.parse_datetime(e_str)
            if s_dt and e_dt:
                st, et = s_dt.timestamp(), e_dt.timestamp()
                if et > st and (et - st) <= 84600:
                    items.append((st, et, summ))

        items.sort(key=lambda x: x[0])
        merged: list[tuple[float, float, str]] = []
        for st, et, summ in items:
            if not merged:
                merged.append((st, et, summ))
            else:
                pst, pet, psum = merged[-1]
                if st <= (pet + 3600.0):
                    merged[-1] = (pst, max(pet, et), psum)
                else:
                    merged.append((st, et, summ))

        active = None
        recent_end = None
        next_s = None
        duty_24h = 0.0
        for s in merged:
            ov_s = max(s[0], now_ts - 21600.0)
            ov_e = min(s[1], now_ts + 64800.0)
            if ov_e > ov_s:
                duty_24h += (ov_e - ov_s) / 3600.0
            if s[0] <= now_ts < s[1]:
                active = s
            elif s[1] <= now_ts and (now_ts - s[1]) <= 57600.0:
                recent_end = s
            elif s[0] > now_ts and next_s is None:
                next_s = s

        def _is_night(shift_tuple: tuple[float, float, str]) -> bool:
            sl = dt_util.as_local(datetime.fromtimestamp(shift_tuple[0], tz=timezone.utc))
            el = dt_util.as_local(datetime.fromtimestamp(shift_tuple[1], tz=timezone.utc))
            return sl.hour >= 18 or sl.hour < 4 or (el.date() > sl.date() and el.hour >= 4)

        sleep_delay_s = float(self.state.get("post_shift_sleep_delay_min", 45.0)) * 60.0
        evening_bed_ts = self._next_occurrence_ts("22:30")
        shift_engaged = (
            self.hass.states.is_state("binary_sensor.united_work_commute_window", "on")
            or self.hass.states.is_state("binary_sensor.united_work_on_duty", "on")
        )

        recent_was_night = _is_night(recent_end) if recent_end else False
        next_is_night = _is_night(next_s) if next_s else False
        next_dur_h = ((next_s[1] - next_s[0]) / 3600.0) if next_s else 0.0
        hrs_to_next = ((next_s[0] - now_ts) / 3600.0) if next_s else 999.0

        if active is not None:
            act_dur = (active[1] - active[0]) / 3600.0
            if act_dur >= 13.5 or duty_24h >= 14.5:
                mode, sleep_ts = "Double Shift", active[1] + sleep_delay_s
            elif _is_night(active):
                mode, sleep_ts = "Night Shift", active[1] + sleep_delay_s
            else:
                mode, sleep_ts = "Day / Training Shift", max(evening_bed_ts, active[1] + sleep_delay_s)
        elif recent_end and recent_was_night and now_ts <= (recent_end[1] + sleep_delay_s + 1800.0):
            rec_dur = (recent_end[1] - recent_end[0]) / 3600.0
            mode = "Double Shift" if rec_dur >= 13.5 else "Night Shift"
            sleep_ts = recent_end[1] + sleep_delay_s
        elif next_s and (next_dur_h >= 13.5 or duty_24h >= 14.5) and hrs_to_next <= 16.0:
            mode, sleep_ts = "Double Shift", next_s[1] + sleep_delay_s
        elif next_s and next_is_night and (shift_engaged or hrs_to_next <= 3.5 or (recent_was_night and hrs_to_next <= 20.0)):
            mode, sleep_ts = "Night Shift", next_s[1] + sleep_delay_s
        elif recent_was_night and (next_s is None or (next_s[0] - recent_end[1]) > 72000.0):
            mode, sleep_ts = "Transition Flip", evening_bed_ts
        elif not recent_was_night and next_s and next_is_night and hrs_to_next <= 14.0:
            mode, sleep_ts = "Transition Flip", next_s[1] + sleep_delay_s
        elif next_s and not next_is_night and hrs_to_next <= 12.0:
            mode, sleep_ts = "Day / Training Shift", max(evening_bed_ts, next_s[1] + sleep_delay_s)
        else:
            mode, sleep_ts = "Day Off", evening_bed_ts

        # Wake-cycle rollover once planned sleep target has passed by >= 45m
        cur_sleep = float(self.state.get("next_sleep_ts", 0.0))
        wake_anchor = float(self.state.get("wake_cycle_anchor_ts", 0.0))
        if cur_sleep > 0 and now_ts > (cur_sleep + 2700.0) and abs(cur_sleep - wake_anchor) > 1800.0:
            self.state["wake_cycle_anchor_ts"] = cur_sleep
            await self.async_reset_cycle()

        changed = False
        if self.state.get("schedule_mode") != mode:
            await self.async_select_schedule_mode(mode, from_auto_sync=True)
            changed = True

        last_auto = float(self.state.get("last_auto_sleep_ts", 0.0))
        if sleep_ts > 0 and abs(sleep_ts - cur_sleep) > 120.0 and (
            cur_sleep == 0 or now_ts > (cur_sleep + 1800.0) or abs(cur_sleep - last_auto) <= 120.0
        ):
            self.state["next_sleep_ts"] = round(sleep_ts)
            self.state["last_auto_sleep_ts"] = round(sleep_ts)
            changed = True

        if changed:
            self.async_save()

    def _resolve_mobile_notify_service(self) -> str | None:
        """Resolve verified notify.mobile_app_<slug> strictly for this person's phone."""
        override = str(self.config.get(CONF_NOTIFY_SERVICE) or "auto").strip()
        if override and override.lower() != "auto":
            svc = override.split(".", 1)[1] if override.startswith("notify.") else override
            if self.hass.services.has_service("notify", svc):
                return svc
            return None

        person_ent = self.config.get(CONF_PERSON_ENTITY)
        if not person_ent:
            return None
        st = self.hass.states.get(person_ent)
        if st is None:
            return None

        ent_reg = er.async_get(self.hass)
        dev_reg = dr.async_get(self.hass)

        for tracker_id in st.attributes.get("device_trackers") or []:
            candidates: list[str] = []
            reg_entry = ent_reg.async_get(tracker_id)
            if reg_entry and reg_entry.platform == "mobile_app" and reg_entry.device_id:
                dev = dev_reg.async_get(reg_entry.device_id)
                if dev:
                    for dev_name in (dev.name_by_user, dev.name):
                        if dev_name:
                            candidates.append(f"mobile_app_{slugify(dev_name)}")
            if "." in tracker_id:
                candidates.append(f"mobile_app_{tracker_id.split('.', 1)[1]}")

            for cand in candidates:
                if self.hass.services.has_service("notify", cand):
                    return cand

        return None

    async def async_send_mobile_alert(
        self,
        title: str,
        message: str,
        tag: str = "fast_status",
        actions: list[dict[str, str]] | None = None,
    ) -> None:
        """Send an isolated actionable mobile_app notification strictly to this person's phone."""
        if not self.state.get("phone_alerts_enabled", True):
            return
        notify_svc = self._resolve_mobile_notify_service()
        if not notify_svc:
            return
        try:
            await self.hass.services.async_call(
                "notify",
                notify_svc,
                {
                    "title": title,
                    "message": message,
                    "data": {
                        "tag": f"{self.person_slug}_{tag}",
                        "channel": "Household Health",
                        "ttl": 0,
                        "priority": "high",
                        "actions": actions or [],
                    },
                },
                blocking=False,
            )
        except Exception as err:
            _LOGGER.debug("Failed mobile alert for %s: %s", self.person_name, err)

    async def _async_evaluate_lifecycle_alerts(self) -> None:
        """Fire isolated phone alerts on Fast Goal Met, Eating Window Closing/Closed, and Caffeine Cutoff."""
        p_up = self.person_slug.upper()

        # 1. Fast Goal Reached
        goal_met = self.is_fasting_goal_met
        if goal_met and not self._goal_alert_sent and self.fasting_elapsed_hours >= 8.0:
            self._goal_alert_sent = True
            await self.async_send_mobile_alert(
                title=f"Fast Target Hit ({self.effective_fasting_target_hours}h)",
                message=(
                    f"{self.state['schedule_mode']} — ready to open your "
                    f"{self.state['eating_window_hours']}h eating window."
                ),
                tag="fast_status",
                actions=[
                    {"action": f"{p_up}_BREAK_FAST_NOW", "title": "Break Fast Now"},
                    {"action": f"{p_up}_BREAK_FAST_30M", "title": "Ate 30m Ago"},
                ],
            )
        elif not goal_met:
            self._goal_alert_sent = False

        # 2. Eating Window 30m Warning & Closed
        if not self.state["fasting_active"] and self.state["window_opened_ts"] > 0:
            w_rem = self.eating_window_remaining_hours
            pro_rem = max(
                int(round(float(self.state["protein_target_g"]) - float(self.state["protein_g_today"]))),
                0,
            )
            if 0.05 < w_rem < 0.5 and not self._window_soon_sent:
                self._window_soon_sent = True
                await self.async_send_mobile_alert(
                    title="30m Left in Eating Window",
                    message=(
                        f"Closes at {self.eating_window_closes_at_str}. "
                        f"{pro_rem}g protein remaining today."
                    ),
                    tag="fast_status",
                    actions=[
                        {"action": f"{p_up}_START_FAST_NOW", "title": "Start Fast Early"},
                        {"action": f"{p_up}_EXTEND_1H", "title": "+1h Window"},
                    ],
                )
            elif w_rem <= 0.01 and not self._window_closed_sent:
                self._window_closed_sent = True
                await self.async_send_mobile_alert(
                    title=f"Eating Window Complete ({self.state['eating_window_hours']}h)",
                    message=f"Ready to start your {self.effective_fasting_target_hours}h fast.",
                    tag="fast_status",
                    actions=[
                        {"action": f"{p_up}_START_FAST_NOW", "title": "Start Fast Now"},
                        {"action": f"{p_up}_START_FAST_30M", "title": "Done 30m Ago"},
                        {"action": f"{p_up}_EXTEND_1H", "title": "+1h Window"},
                    ],
                )

        # 3. Pre-Sleep Caffeine Cutoff Crossing
        caf_allowed = self.is_caffeine_allowed
        hrs = self.hours_to_sleep
        if (
            self._prev_caffeine_allowed is True
            and not caf_allowed
            and hrs is not None
            and hrs > 0.5
        ):
            await self.async_send_mobile_alert(
                title="Caffeine Cutoff Active",
                message=self.caffeine_guidance,
                tag="caffeine_warn",
                actions=[{"action": f"{p_up}_LOG_CAF", "title": "Log Serving Taken"}],
            )
        self._prev_caffeine_allowed = caf_allowed

    @callback
    def _async_handle_mobile_action(self, event: Event) -> None:
        """Route person-prefixed Companion App notification taps strictly to this person."""
        action = str(event.data.get("action") or "")
        prefix = f"{self.person_slug.upper()}_"
        if not action.startswith(prefix):
            return
        cmd = action[len(prefix) :]
        if cmd == "BREAK_FAST_NOW":
            self.hass.async_create_task(self.async_break_fast(0.0))
        elif cmd == "BREAK_FAST_30M":
            self.hass.async_create_task(self.async_break_fast(30.0))
        elif cmd == "START_FAST_NOW":
            self.hass.async_create_task(self.async_start_fast(0.0))
        elif cmd == "START_FAST_30M":
            self.hass.async_create_task(self.async_start_fast(30.0))
        elif cmd == "EXTEND_1H":
            self.hass.async_create_task(self.async_extend_window(1.0))
        elif cmd == "LOG_CAF":
            self.hass.async_create_task(self.async_log_intake(caffeine_servings=1))
