# Household Health & Shift Fasting (HACS Custom Integration)

Per-person **Home Assistant Device** integration combining intermittent fasting, shift-schedule circadian syncing, daily macros/hydration/weight tracking, and **Male vs. Female biological health profiles** — with zero YAML helper sprawl.

## Installation

### Option A: Instant Local Drop-In
1. Copy `custom_components/household_health` into `/config/custom_components/household_health` on Home Assistant.
2. Restart Home Assistant Core once.
3. Go to **Settings → Devices & Services → + Add Integration → Household Health & Fasting**.

### Option B: Via HACS (GitHub Custom Repository)
1. Push the contents of this archive (`hacs.json` + `custom_components/household_health/`) to a GitHub repository.
2. In Home Assistant, open **HACS → top-right 3-dot menu → Custom repositories**, paste your GitHub repo URL, choose **Integration**, and click **Download**.
3. Restart Home Assistant Core once, then add people via **Settings → Devices & Services**.

## Adding People ("+ Add Entry" → Dedicated Person Device)

Click **+ Add Entry** on the **Household Health & Fasting** integration card for each person:
1. **Home Assistant Person / User Dropdown**: Automatically pulls existing `person.*` entities and active HA User accounts (filtering out people already added) and resolves each person's Companion App `notify.mobile_app_*` phone target automatically.
2. **Biological Health Tracking Profile Dropdown**:
   - **Male Profile**: Male Mifflin-St Jeor BMR/TDEE (`+5`), US Navy Male Circumference Body-Fat % (`waist - neck`), Lean Body Mass (`lb`), Waist-to-Height Visceral Risk Ratio (`<0.50`), `Creatine (5g)` daily switch, `38g` fiber target, and Shift/Sleep Circadian Recovery Readiness score.
   - **Female Profile**: Female Mifflin-St Jeor BMR/TDEE (`-161`), 5-Phase Menstrual Cycle engine (`Menstrual`, `Follicular`, `Ovulatory Window`, `Early Luteal`, `Late Luteal`), **Cycle-Synced Fasting** (automatically softens fasts to 13h–14h and adds a `+120 kcal` luteal fuel buffer in Late Luteal to avoid cortisol spikes, while running full 16h+ targets in Follicular/Ovulatory), **Life-Stage Selector** (`Cycle-Synced`, `Regular Fixed`, `Perimenopause`, `Pregnancy`, `Postpartum / Nursing`), native `Last Period Start` calendar picker + `Log Period Today` button (auto-updating rolling cycle length), `Cycle Symptom` selector, `Iron / Prenatal` switch, US Navy Female Body-Fat % (`waist + hip - neck`), and Waist-to-Hip Ratio.
3. **Work Shift Calendar (Optional)**:
   - Select `calendar.united_work` for shift workers to enable contiguous overtime merging, automatic `Night Shift` / `Double Shift` / `Transition Flip` / `Day / Training Shift` / `Day Off` presets, dynamic post-shift sleep targets, and post-sleep wake-cycle counter resets.
   - Leave blank for daytime routines (`Standard 16:8`, `Gentle 14:10`, `Circadian 13:11`, `Extended 18:6`, `Flexible 12:12`) with automatic 04:00 AM daily rollovers.
