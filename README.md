[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![License][license-shield]](LICENSE)
![Project Maintenance][maintenance-shield]

[![Donate via PayPal](https://img.shields.io/badge/Donate-PayPal-blue.svg?style=for-the-badge&logo=paypal)](https://www.paypal.me/cyberjunkynl/)
[![Sponsor on GitHub](https://img.shields.io/badge/Sponsor-GitHub-red.svg?style=for-the-badge&logo=github)](https://github.com/sponsors/cyberjunky)

# Garmin Connect

The **Garmin Connect** integration connects your [Garmin Connect](https://connect.garmin.com/) cloud service to Home Assistant, enabling users to monitor their health and fitness data from Garmin wearable devices directly in Home Assistant.

The integration provides **130+ sensors** across the following categories:

- **Daily health metrics** — Steps, distance, floors climbed, calories burned
- **Heart rate monitoring** — Resting, min, max, and 7-day average heart rate
- **HRV (Heart Rate Variability)** — Status, weekly/nightly averages, baseline metrics
- **Stress tracking** — Average/max stress levels, stress duration breakdowns
- **Sleep analysis** — Total sleep, deep/light/REM sleep, sleep score, sleep need, bedtime/wake targets
- **Body Battery** — Current level, charged/drained values
- **Body composition** — Weight, BMI, body fat, muscle mass, bone mass, hydration
- **Training metrics** — Training readiness, training status, lactate threshold, endurance/hill scores, power-to-weight and FTP by sport
- **Activities & workouts** — Last activity, recent activities list, workout tracking
- **Goals & badges** — Active/future goals, goal history, earned badges
- **Blood pressure** — Systolic, diastolic, pulse measurements
- **Menstrual cycle tracking** — Cycle phase, day, fertile window (disabled by default)
- **Gear tracking** — Dynamic sensors for shoes, bikes, and other equipment
- **Hydration** — Daily intake, goals, sweat loss

![screenshot](https://github.com/cyberjunky/home-assistant-garmin_connect/blob/main/screenshots/garmin_connect.png?raw=true "Screenshot Garmin Connect")

## Prerequisites

- A [Garmin Connect](https://connect.garmin.com/) account
- At least one Garmin device synced to your account
- If you have MFA (Multi-Factor Authentication) enabled, you'll need access to your authentication method during setup

## Installation

### HACS (Recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=cyberjunky&repository=home-assistant-garmin_connect&category=integration)

Alternatively:

1. Install [HACS](https://hacs.xyz) if not already installed
2. Search for "Garmin Connect" in HACS
3. Click **Download**
4. Restart Home Assistant
5. Add via **Settings** → **Devices & Services**

### Manual Installation

1. Copy `custom_components/garmin_connect` to your `<config>/custom_components/` directory
2. Restart Home Assistant
3. Add via **Settings** → **Devices & Services**

## Configuration

1. Navigate to **Settings** → **Devices & Services**
2. Click **+ Add Integration**
3. Search for **"Garmin Connect"**
4. Enter your Garmin Connect email and password (tick **Use Garmin Connect China** for .cn accounts)
5. If MFA is enabled, enter the verification code when prompted

### Options

After setup, configure these options via the integration's **Configure** button:

| Option | Default | Description |
|--------|---------|-------------|
| Scan interval | 300 | How often to fetch data in seconds (60–3600) |

## Data updates

The integration uses cloud polling to fetch data from Garmin Connect servers. Data is refreshed based on the configured scan interval (default: 5 minutes). Ten independent coordinators fetch data in parallel:

| Coordinator | Data |
|-------------|------|
| Core | Steps, distance, calories, heart rate, stress, sleep, body battery, SpO2, respiration, intensity |
| Activity | Last activity, recent activities, workouts |
| Training | Training readiness/status, HRV, lactate threshold, endurance/hill scores, power-to-weight and FTP by sport |
| Body | Weight, BMI, body fat, muscle mass, hydration, fitness age |
| Goals | Active/future goals, goal history, badges, user points |
| Gear | Shoes, bikes, equipment usage and distance |
| Blood Pressure | Systolic, diastolic, pulse |
| Menstrual | Cycle phase, day, fertile window |
| Nutrition | Consumed calories & macros, goals, per-meal breakdown (Connect+, disabled by default) |
| Move IQ | Walks, runs and rides the watch detects on its own (disabled by default) |

> **Yesterday's totals:** every poll asks Garmin for *today*. If the watch only uploads after midnight, the last hours of the previous day never reach the daily sensors. The `Yesterday …` stress, Body Battery, resting heart rate, intensity minutes and active calories sensors fix that. They are **disabled by default**: enable the ones you want under **Settings → Devices & services → Garmin Connect → Entities**. While at least one is enabled, the previous day's summary is read again when the date rolls over and when a new watch sync lands (one extra API call each time); with none enabled, nothing extra is fetched. Use them for end-of-day reports, or `garmin_connect.get_day_summary` for any other date.

> **Tip:** Garmin devices sync to Garmin Connect when in Bluetooth range of the paired phone or via WiFi. Sensors update after your device syncs to Garmin Connect **and** the integration polls for new data.

## Sensors

All sensors are created under a single "Garmin Connect" device. Entity IDs follow the pattern `sensor.garmin_connect_[sensor_name]`.

> **Note:** Most sensors are enabled by default. Menstrual cycle, nutrition and Move IQ sensors are disabled by default and can be enabled in the entity settings. Sensor values depend on your Garmin devices and connected apps — not all data may be available for your account.

### Activity & Steps

| Sensor | Description |
|--------|-------------|
| Steps | Daily step count |
| Daily Step Goal | Your configured step target |
| Distance | Distance walked/run in meters |
| Yesterday Steps / Distance | Previous day's complete totals |
| Yesterday Active Calories | Previous day's final active calories |
| Weekly Step / Distance Avg | 7-day averages |
| Floors Ascended / Descended | Floors climbed and descended |
| Floors Ascended Distance | Vertical distance climbed in meters |

### Calories

| Sensor | Description |
|--------|-------------|
| Calories | Total daily calories |
| Active Calories | Calories from activity |
| BMR Calories | Basal metabolic rate calories |
| Burned / Consumed / Remaining Calories | Calorie tracking |

### Heart Rate

| Sensor | Description |
|--------|-------------|
| Resting Heart Rate | Daily resting HR |
| Min / Max Heart Rate | Daily HR range |
| 7-Day Average Resting Heart Rate | Weekly resting HR average |
| Latest Heart Rate | Newest heart rate sample Garmin has, with its `measurement_time`; disabled by default (see below) |

> **Latest heart rate** is not live: Garmin only receives heart rate samples (about every 2 minutes) when your watch syncs, so this is the last sample from the last sync. It's disabled by default because it costs a request; while enabled, that request is made once per new watch sync, not on every poll. Its age in minutes, for a template or automation (empty while there's no sample): `{% set t = state_attr('sensor.garmin_connect_latest_heart_rate', 'measurement_time') %}{{ ((now() - t).total_seconds() / 60) | round(0) if t else none }}`
| Min / Max Average Heart Rate | Average min/max HR |
| Abnormal Heart Rate Alerts | Count of abnormal HR alerts |

### HRV (Heart Rate Variability)

| Sensor | Description |
|--------|-------------|
| HRV Status | Current HRV status (balanced, low, etc.) |
| HRV Weekly Average | 7-day HRV average |
| HRV Last Night Average | Overnight HRV average |
| HRV Last Night 5-Min High | Peak 5-minute HRV during sleep |
| HRV Baseline | Personal HRV baseline range |

### Stress & Recovery

| Sensor | Description |
|--------|-------------|
| Average / Max Stress Level | Stress measurements |
| Stress Qualifier | Overall stress descriptor |
| Total Stress Duration | Total time in stress |
| Rest / Activity / Low / Medium / High Stress Duration | Duration breakdowns |
| Stress Percentage | Percentage breakdowns by category |
| Yesterday Average / Max Stress | Previous day's final stress (attribute `date`) |
| Yesterday Stress / High Stress / Rest Duration | Previous day's final durations in minutes |
| Yesterday Resting Heart Rate | Previous day's resting heart rate |
| Yesterday Intensity Minutes | Previous day's moderate + 2× vigorous (attributes `moderate`, `vigorous`) |

### Sleep

| Sensor | Description |
|--------|-------------|
| Sleep Score | Overall sleep quality score; attributes carry the qualifier and the per-component qualifiers (duration, stress, awakenings, restlessness, REM/light/deep) plus Garmin's feedback keys |
| Average Sleep Stress | Stress level averaged over the sleep window; attributes `qualifier`, `optimal_start`, `optimal_end`, and `sleep_stress` (the overnight samples as `[{time, value}]`, not stored in history) |
| Sleep Awakenings | Number of times you woke up during the night |
| Sleep Restless Moments | Number of restless moments during the night |
| Average Sleep Heart Rate | Heart rate averaged over the sleep window (bpm) |
| Sleep Body Battery Change | Body battery gained (or lost) overnight |
| Sleep Need | Target sleep need in minutes |
| Sleep Duration | Total time asleep |
| Total Sleep Duration | Total sleep window duration |
| Awake Duration | Time awake during sleep |
| Deep / Light / REM Sleep | Time in each sleep stage |
| Bedtime / Wake Time | Actual bedtime and wake timestamps |
| Optimal Bedtime / Optimal Wake Time | Recommended sleep timing timestamps |
| Nap Time | Daytime nap duration |
| Unmeasurable Sleep | Unclassified sleep time |

To draw last night's stress curve, for example with [apexcharts-card](https://github.com/RomRider/apexcharts-card):

```yaml
type: custom:apexcharts-card
header:
  show: true
  title: Sleep stress
graph_span: 16h
span:
  end: day
  offset: -12h
series:
  - entity: sensor.garmin_connect_average_sleep_stress
    name: Stress
    type: area
    data_generator: |
      return (entity.attributes.sleep_stress || []).map(
        (p) => [new Date(p.time).getTime(), p.value]
      );
```

### Body Battery

| Sensor | Description |
|--------|-------------|
| Body Battery | Current energy level (0–100); attributes `level`, `feedback`, `feedback_long` and `feedback_timestamp` (Garmin's own assessment), and `timeline` (today's samples as `[{time, value}]`, about every 3 minutes, not stored in history) |
| Charged / Drained | Energy gained and spent |
| Highest / Lowest | Daily peak and low |
| Yesterday Highest / Lowest / Charged / Drained | Previous day's final Body Battery |

The samples only reach Garmin when your watch syncs. They cost one extra request per watch sync while the Body Battery sensor is enabled. With the sensor disabled, they are only requested once, when the integration starts or reloads. To draw today's curve with [apexcharts-card](https://github.com/RomRider/apexcharts-card):

```yaml
type: custom:apexcharts-card
header:
  show: true
  title: Body Battery
graph_span: 24h
span:
  start: day
yaxis:
  - min: 0
    max: 100
series:
  - entity: sensor.garmin_connect_body_battery
    name: Body Battery
    type: area
    data_generator: |
      return (entity.attributes.timeline || []).map(
        (p) => [new Date(p.time).getTime(), p.value]
      );
```

### Body Composition

| Sensor | Description |
|--------|-------------|
| Weight | Body weight in kg, attribute `measurement_time` (timestamp of the weigh-in) |
| BMI | Body Mass Index |
| Body Fat / Body Water | Percentage measurements |
| Muscle Mass / Bone Mass | Mass measurements in kg |
| Visceral Fat | Visceral fat percentage |
| Physique Rating | Body physique rating |
| Metabolic Age | Estimated metabolic age in years |

> **Metabolic age shows a huge number in the Garmin Connect app?** For uploaded measurements (e.g. via `add_body_composition`) and some scale imports, Garmin stores metabolic age in milliseconds, so 52 years shows as 1640960152000 in the app. The sensor converts it back to years. The app's display is Garmin's and can't be fixed from here.

### Hydration

| Sensor | Description |
|--------|-------------|
| Hydration | Daily water intake (ml) |
| Hydration Goal | Target intake |
| Hydration Daily Average | Average daily intake |
| Hydration Sweat Loss | Estimated fluid loss |
| Hydration Activity Intake | Intake during activities |

### Blood Pressure

| Sensor | Description |
|--------|-------------|
| Systolic | Systolic blood pressure (mmHg) |
| Diastolic | Diastolic blood pressure (mmHg) |
| Pulse | Pulse from blood pressure reading (bpm) |

### Health Monitoring

| Sensor | Description |
|--------|-------------|
| Average / Lowest / Latest SpO2 | Blood oxygen levels |
| Latest SpO2 Time | When SpO2 was last measured |
| Highest / Lowest / Latest Respiration | Breathing rate (brpm) |
| Latest Respiration Time | When respiration was last measured |
| Average Sleep Respiration | Breathing rate averaged over the sleep window (brpm) |
| Skin Temperature Change | Nightly skin temperature change from your baseline (devices with a skin temperature sensor); attribute `calibration_days` |
| Average Altitude | Average monitoring altitude |

### Fitness & Training

| Sensor | Description |
|--------|-------------|
| Fitness Age / Achievable / Previous Fitness Age | Estimated fitness ages |
| Vigorous Days / Vigorous Minutes per Week | The two activity factors of Fitness Age: weekly averages over the last weeks (`weeks_averaged`), with Garmin's `target` and the `potential_fitness_age` reaching it would give |
| Chronological Age | Your actual age |
| Endurance Score | Overall endurance rating |
| Hill Score | Hill running/climbing score |
| Training Readiness | Training readiness score (%) |
| Morning Training Readiness | Wake-up readiness score (%) |
| Training Status | Current training status phrase |
| VO2 Max | Most recent VO2 Max value (mL/(kg·min)) |
| VO2 Max Cycling | Most recent cycling VO2 Max (mL/(kg·min)) |
| Heat Acclimation | Heat acclimation (%), attribute `trend` |
| Altitude Acclimation | Altitude acclimation (m), attributes `trend` and `current_altitude` |
| Lactate Threshold HR | Lactate threshold heart rate (bpm) |
| Lactate Threshold Speed | Lactate threshold pace (m/s) |
| Power to Weight [Sport] | Dynamic per-sport power-to-weight sensor (W/kg), e.g. Running, Cycling |
| FTP [Sport] | Dynamic per-sport functional threshold power sensor (W), e.g. Running, Cycling |
| Next Alarm | Next scheduled alarm time, from the alarms Garmin syncs to its cloud (see below) |
| Solar Intensity | Solar charging utilization (%) at the moment of the last sync, for solar-capable devices |
| Average Solar Intensity | Solar charging utilization (%) averaged over today's readings so far |
| Solar Time Gained | Extra battery time gained from solar today (minutes), resets daily |
| Devices | Number of registered Garmin devices, with per-device details and last used device as attributes |
| Connected Sensors | Number of paired ANT+/BLE sensors (power meters, HR straps, etc.), with per-sensor id and battery status as attributes |

> **Solar** data costs one request per device on every update, because Garmin is asked for each of them. Without a solar watch, disable the three solar sensors; with all of them disabled, solar data isn't fetched at all.

> **Next alarm** only sees the alarms Garmin makes available through its API. For some devices that is not all of them: for the CIRQA, only the first two alarms in the Garmin Connect app's list (sorted by time of day) come through, so a later alarm can be missing ([#628](https://github.com/cyberjunky/home-assistant-garmin_connect/issues/628)). The integration can't read alarms Garmin doesn't provide.

> Power-to-weight and FTP sensors are created dynamically for each available sport in your Garmin training data. Names are formatted like `Power to Weight Running` and `FTP Running`.

### Goals & Achievements

| Sensor | Description |
|--------|-------------|
| Active Goals | Number of in-progress goals with progress |
| Future Goals | Upcoming scheduled goals |
| Goals History | Last 10 completed goals with status |
| Badges | Total badges earned |
| User Points / User Level | Gamification metrics |
| Lifetime Steps / Distance / Calories / Active Days | Lifetime totals from your Garmin Connect profile (refreshed at most hourly); disabled by default, see below |

> **Lifetime totals** are disabled by default; enable the sensors you want. Garmin only provides lifetime totals when they are shown in your Garmin Connect profile: on the web, open **Account Settings → Public Profile** and under **Show in profile** enable **Lifetime Totals**. Your profile can stay visible to **Only me**, so nothing becomes public. Until then the lifetime sensors are unavailable and a Repairs issue explains the setting; it clears itself once the totals come through, on the next update. With all lifetime sensors disabled, lifetime totals aren't fetched at all.

> Goal sensors include detailed attributes: `goalType`, `targetValue`, `currentValue`, `progressPercent`, `startDate`, `endDate`, and `activityType`.

### Activity Tracking

| Sensor | Description |
|--------|-------------|
| Last Activity | Most recent activity with details; rides include `averageBikeCadence` / `maxBikeCadence`, also for types like mountain biking where Garmin leaves cadence out of the list |
| Last Activities | Recent activities list (attributes) |
| Dogs | Number of dogs on your account (diagnostic); their Garmin IDs are in the `dogs` attribute |
| Last Workout / Workouts | Scheduled/planned training sessions |
| Today's Scheduled Workout | Today's training-calendar session, e.g. from a Garmin Coach plan, with its steps and targets (see below) |
| Next Scheduled Workout | The next upcoming training-calendar session (today or later), with its steps and targets (see below) |
| Training Plan Goal Event | Goal race from the active plan, or the primary/next race on your calendar: name, target distance, date, `days_until_event` countdown, projected/predicted time |
| Upcoming Events | Number of upcoming races/events (up to a year ahead), each in the `events` attribute with the same fields as the goal event |
| Last Synced | Last device sync timestamp |

#### Workout steps and targets

For a workout from your workout library (created in Garmin Connect, or synced from a service such as Final Surge or TrainingPeaks), the Today's and Next Scheduled Workout sensors include its structure:

- `workoutSteps`: one entry per step: `stepType` (`warmup`, `interval`, `recovery`, `cooldown`, ...), how it ends (`endCondition` + `endConditionValue`: meters for distance, seconds for time), and its target (`targetType` + `targetValueOne`/`targetValueTwo`, or `zoneNumber`). Repeats are `{"stepType": "repeat", "numberOfIterations": n, "steps": [...]}`. Targets are in Garmin's units: bpm, watts, m/s for pace and speed.
- `steps_summary`: one readable line per step, e.g. `Interval 4.83 km @ 141–159 bpm` or `4× (Interval 400 m @ 4:00–4:30 /km; Recovery 1:30 @ HR zone 2)`. Distances and paces are metric.
- `estimatedDistanceInMeters`, `estimatedDurationInSecs`, `workoutProvider`

Garmin Coach / adaptive-plan sessions have no library workout. Their duration and steps are read from the training plan instead, for the coming 7 days, at most hourly and again when the plan changes. If Garmin doesn't return them, or it isn't clear which plan workout belongs to the session, the session comes without steps.

Example notification with today's workout:

```yaml
action: notify.mobile_app_phone
data:
  title: "{{ states('sensor.garmin_connect_today_s_scheduled_workout') }}"
  message: "{{ (state_attr('sensor.garmin_connect_today_s_scheduled_workout', 'steps_summary') or []) | join('\n') }}"
```

Scheduled workouts, the training plan's goal event (target race) and your other upcoming races and events (up to a year ahead) are also exposed as a `calendar.garmin_connect_scheduled_workouts` calendar entity — usable with HA's built-in Calendar dashboard card, `calendar.get_events`, and `trigger: calendar` automations. Workouts of the coming 7 days, and the next one, list their duration and steps as the event description. The `upcoming` attribute of the Next Scheduled Workout sensor has the same details.

> **Note on adaptive/Coach plans:** don't expect a full plan's worth of sessions here. Garmin only assigns the *next* workout once it sees how the current one goes, so there's typically exactly one scheduled workout at a time, plus the plan's goal event far out on the calendar — with nothing in between. Confirmed directly against Garmin Connect's own calendar UI, not just this integration's access to it: the gap is real on Garmin's side.

### Blood Pressure

> Requires a Garmin blood pressure device (e.g., Index BPM). Sensors are populated from the most recent measurement.

| Sensor | Description |
|--------|-------------|
| Blood Pressure Systolic | Systolic blood pressure (mmHg) |
| Blood Pressure Diastolic | Diastolic blood pressure (mmHg) |
| Blood Pressure Pulse | Pulse from blood pressure reading (bpm) |
| Blood Pressure Category | Category name (e.g., Normal, Elevated) |
| Blood Pressure Measurement Time | Local timestamp of the measurement |

### Menstrual Cycle Tracking

| Sensor | Description |
|--------|-------------|
| Cycle Phase | Current menstrual phase |
| Cycle Day | Day of the current cycle |
| Cycle Type | Type of cycle tracking |
| Cycle Start | Start date of current cycle |
| Period Length | Period length (days) |
| Days Until Next Phase | Days remaining in current phase |
| Fertile Window Start / End | Predicted fertile window |
| Next Predicted Cycle Start | Predicted start of next cycle |

> Menstrual cycle sensors are disabled by default and only available if tracking is enabled in your Garmin Connect account.

### Nutrition

> Requires a **Garmin Connect+** subscription with nutrition logging set up in the Garmin Connect app. Without Connect+, sensors report `unknown` — enable them in entity settings after confirming your account has nutrition data.

| Sensor | Unit | Notes |
|--------|------|-------|
| Nutrition consumed calories | kcal | Per-meal breakdown in `meals` attribute |
| Nutrition consumed protein / fat / carbs | g | Daily totals from nutrition log |
| Nutrition calorie / protein / fat / carbs goal | kcal / g | Targets from your meal plan |
| Nutrition remaining calories | kcal | Goal minus consumed (may be negative) |
| Nutrition logged entries | entries | Count of food log entries today |
| Nutrition last logged | timestamp | Most recent log entry (UTC) |

Nutrition sensors are disabled by default. Enable them under **Settings → Devices & services → Garmin Connect → Entities**.

> **Statistics caveat:** Editing or deleting meals in the Garmin app can decrease daily totals. Long-term statistics may not reflect retroactive changes accurately.

Meals logged via the `add_nutrition_log` service appear after the next poll (default 5 minutes).

**Automation example** — evening protein reminder:

```yaml
alias: Low protein reminder
trigger:
  - platform: time
    at: "20:00:00"
condition:
  - condition: template
    value_template: >
      {{ states('sensor.garmin_connect_nutrition_consumed_protein') | float(0)
         < states('sensor.garmin_connect_nutrition_protein_goal') | float(1) * 0.8 }}
action:
  - service: notify.mobile_app
    data:
      message: "You're below 80% of your protein goal today."
```

### Move IQ

Move IQ is the watch's automatic detection of walks, runs, rides and other movement you did not start an activity for. These events are not saved activities, so the activity sensors never see them; Garmin Connect lists them only in the day's timeline.

| Sensor | Unit | Notes |
|--------|------|-------|
| Move IQ minutes today | min | Daily total; `by_type` (count and minutes per activity type) and `last_7_days` attributes |
| Move IQ events today | events | Daily total |
| Move IQ walking / running / cycling minutes today | min | Daily total for one type (0 when none was detected); `events` attribute |
| Last Move IQ event | timestamp | Start of the newest event; `activity_type`, `end_time`, `duration_minutes`, and `recent_events` (the last 7 days, not recorded) |

Move IQ sensors are disabled by default; while none is enabled, nothing is fetched. Once one is enabled, each poll reads today's events (one API call) and the 6 days before at most once an hour, since the watch can sync them late. Events show up after the watch syncs.

The daily totals reset at the start of the Garmin calendar day and keep long-term statistics, so weekly, monthly or yearly figures need no extra sensors. For example, cycling minutes per week:

```yaml
type: statistics-graph
entities:
  - sensor.garmin_connect_move_iq_cycling_minutes_today
stat_types:
  - change
period: week
chart_type: bar
days_to_show: 90
```

### Gear Tracking

Gear sensors are dynamically created for each piece of equipment registered in Garmin Connect (shoes, bikes, etc.). They track total distance in meters and include attributes like `gear_uuid`, `total_activities`, `total_duration_seconds`, `days_used`, `notes`, `gear_make_name`, `gear_model_name`, and `default_for_activity`. Retired gear is included (`gear_status_name: retired`).

## Activity Route Map

The `Last Activity Route` sensor (`sensor.garmin_connect_last_activity_route`) contains a `polyline` attribute with GPS coordinates when the activity has GPS data. This can be displayed on a map using the included custom Lovelace card.

**Installation:**

Nothing to install. The integration serves the card (and Leaflet, which it uses to draw the map) itself and loads it in the frontend automatically. After installing or updating, hard refresh your browser (Ctrl+Shift+R).

> **Upgrading from a manual install?** Earlier versions required copying the card to `<config>/www/` and adding it as a dashboard resource. You can remove that resource (**Settings → Dashboards → ⋮ → Resources**, URL `/local/garmin-polyline-card.js`) and delete `garmin-polyline-card.js`, `leaflet.js` and `leaflet.css` from `<config>/www/`. Leaving them in place does no harm.

**Usage:**

```yaml
type: custom:garmin-polyline-card
entity: sensor.YOUR_PREFIX_last_activity_route
attribute: polyline
title: Last Activity Route
height: 400px
color: "#FF5722"
```

> **Note:** The entity ID depends on your account name. Find yours in **Settings → Devices & Services → Garmin Connect** or search for `last_activity_route` in Developer Tools → States.

| Option | Default | Description |
|--------|---------|-------------|
| `entity` | (required) | Sensor entity with polyline attribute |
| `attribute` | `polyline` | Attribute containing GPS coordinates |
| `title` | `Activity Route` | Card title |
| `height` | `300px` | Map height |
| `color` | `#FF5722` | Route line color |
| `weight` | `4` | Route line thickness |

![Activity Route Map](screenshots/polyline-card.png)

## Actions (Services)

### garmin_connect.set_active_gear

Set gear as the default for an activity type.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `gear_uuid` | No* | UUID of the gear (from sensor attributes) |
| `entity_id` | No* | Alternatively, select a gear sensor entity |
| `activity_type` | Yes | `running`, `cycling`, `hiking`, `walking`, `swimming`, `other` |
| `setting` | No | `set this as default, unset others` / `set as default` / `unset default` |

*Either `gear_uuid` or `entity_id` is required.

```yaml
action: garmin_connect.set_active_gear
data:
  entity_id: sensor.garmin_connect_my_running_shoes
  activity_type: running
  setting: "set this as default, unset others"
```

### garmin_connect.add_body_composition

Record body composition metrics to Garmin Connect.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `entity_id` | No | Garmin Connect entity whose account should receive the measurement |
| `weight` | Yes | Weight in kg |
| `timestamp` | No | ISO datetime (defaults to now) |
| `bmi` | No | Body Mass Index |
| `percent_fat` | No | Body fat percentage |
| `percent_hydration` | No | Hydration percentage |
| `visceral_fat_mass` | No | Visceral fat in kg |
| `bone_mass` | No | Bone mass in kg |
| `muscle_mass` | No | Muscle mass in kg |
| `basal_met` | No | Basal metabolic rate (kcal) |
| `active_met` | No | Active metabolic rate (kcal) |
| `physique_rating` | No | Physique rating (1–9) |
| `metabolic_age` | No | Metabolic age in whole years (decimals are dropped) |
| `visceral_fat_rating` | No | Visceral fat rating (1–59) |

```yaml
action: garmin_connect.add_body_composition
data:
  entity_id: sensor.garmin_connect_weight
  weight: 82.3
  percent_fat: 23.6
  muscle_mass: 35.5
```

### garmin_connect.add_blood_pressure

Record a blood pressure measurement.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `entity_id` | No | Garmin Connect entity whose account should receive the measurement |
| `systolic` | Yes | Systolic pressure (70–260 mmHg) |
| `diastolic` | Yes | Diastolic pressure (40–150 mmHg) |
| `pulse` | No | Pulse rate (20–250 bpm) |
| `timestamp` | No | ISO datetime (defaults to now) |
| `notes` | No | Additional notes |

```yaml
action: garmin_connect.add_blood_pressure
data:
  entity_id: sensor.garmin_connect_blood_pressure_systolic
  systolic: 120
  diastolic: 80
  pulse: 60
  notes: "Morning measurement"
```

### garmin_connect.add_hydration

Log a hydration intake to Garmin Connect. Use a negative value to subtract from today's total.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `entity_id` | No | Garmin Connect entity whose account should receive the measurement |
| `value_in_ml` | Yes | Amount in millilitres (negative to subtract) |
| `timestamp` | No | ISO datetime (defaults to now) |

```yaml
action: garmin_connect.add_hydration
data:
  entity_id: sensor.garmin_connect_hydration
  value_in_ml: 250
```

### garmin_connect.create_activity

Create a manual activity in Garmin Connect.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `entity_id` | No | Garmin Connect entity whose account should receive the activity |
| `activity_name` | Yes | Name of the activity |
| `activity_type` | Yes | `running`, `cycling`, `walking`, `hiking`, `swimming`, `fitness_equipment`, `other` |
| `duration_min` | Yes | Duration in minutes (1–1440) |
| `start_datetime` | No | ISO datetime (defaults to now) |
| `distance_km` | No | Distance in kilometres |
| `time_zone` | No | Time zone (defaults to HA config) |

```yaml
action: garmin_connect.create_activity
data:
  entity_id: sensor.garmin_connect_last_activity
  activity_name: "Morning Run"
  activity_type: running
  duration_min: 30
  distance_km: 5.0
```

### garmin_connect.upload_activity

Upload an activity file (FIT, GPX, TCX) to Garmin Connect. Admin users only; automations and scripts can always use it.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `entity_id` | No | Garmin Connect entity whose account should receive the upload |
| `file_path` | Yes | `.fit`, `.gpx` or `.tcx` file in `<config>/garmin_activities/` or in a directory listed in `allowlist_external_dirs`; absolute or relative to the HA config directory |

```yaml
action: garmin_connect.upload_activity
data:
  entity_id: sensor.garmin_connect_last_activity
  file_path: "garmin_activities/morning_run.fit"
```

### garmin_connect.download_activity

Download an activity file from Garmin Connect and save it on the HA host. Supports response data with the saved path and size. Admin users only; automations and scripts can always use it.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `entity_id` | No | Garmin Connect entity whose account owns the activity |
| `activity_id` | Yes | Garmin activity ID (see `last_activity` sensor attributes) |
| `file_format` | No | `fit` (default, extracted from original zip), `original` (raw zip), `tcx`, `gpx`, `kml`, `csv` |
| `file_path` | No | Target file or directory in `<config>/garmin_activities/` or in a directory listed in `allowlist_external_dirs`. A file name must end in the format's extension (`.zip` for `original`). Defaults to `<config>/garmin_activities/activity_<id>.<format>` |
| `overwrite` | No | Replace the file if it already exists (default `false`; an existing file is an error) |

```yaml
action: garmin_connect.download_activity
data:
  activity_id: 23545484677
  file_format: gpx
response_variable: download
```

### garmin_connect.get_day_summary

Return the daily summary for any date (response only). Useful to backfill a day that was missed, or to read a past day in a script.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `entity_id` | No | Garmin Connect entity whose account to read |
| `date` | Yes | Date to read, e.g. `2026-10-16` |

The response has `date`, `summary` (the same fields as the `Yesterday …` sensors, plus `totalSteps` and `totalDistanceMeters`) and `raw` (Garmin's full daily summary).

```yaml
action: garmin_connect.get_day_summary
data:
  date: "2026-10-16"
response_variable: day
```

### garmin_connect.get_sleep_data

Return the overnight series of the night that ends on a date (response only). The sleep sensors only carry the night's totals; use this to chart Pulse Ox or heart rate minute by minute, or to keep each night's samples in a database. One API call; nothing is polled.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `entity_id` | No | Garmin Connect entity whose account to read |
| `date` | Yes | Day the night ends on, e.g. `2026-10-17` |

The response has `date`, `sleep_start` and `sleep_end`, and these lists (times in UTC, unmeasured samples dropped):

| Key | Items | Notes |
|-----|-------|-------|
| `spo2` | `{time, value, confidence}` | Pulse Ox, one reading a minute while Pulse Ox sleep tracking is on; `confidence` when Garmin reports it |
| `heart_rate` | `{time, value}` | Every 2 minutes |
| `respiration` | `{time, value}` | Breaths per minute |
| `movement` | `{start, end, level}` | One span a minute |
| `stages` | `{start, end, stage}` | `deep`, `light`, `rem` or `awake` |
| `restless_moments` | `{time, value}` | |

`raw` holds Garmin's full sleep record.

```yaml
action: garmin_connect.get_sleep_data
data:
  date: "2026-10-17"
response_variable: night
```

### garmin_connect.add_nutrition_log

Log a Quick Add nutrition entry to Garmin Connect. Requires a Connect+ subscription and initial nutrition setup in the Garmin Connect app.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `entity_id` | No | Garmin Connect entity whose account should receive the entry |
| `calories` | Yes | Calories (0–10000 kcal) |
| `carbs` | No | Carbohydrates in grams |
| `protein` | No | Protein in grams |
| `fat` | No | Fat in grams |
| `name` | No | Label for the entry (defaults to `Quick Add`) |
| `timestamp` | No | ISO datetime (defaults to now) |

```yaml
action: garmin_connect.add_nutrition_log
data:
  entity_id: sensor.garmin_connect_calories
  calories: 650
  carbs: 80
  protein: 35
  fat: 20
  name: "Lunch"
```

### garmin_connect.add_gear_to_activity

Associate gear with a specific activity.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `activity_id` | Yes | Activity ID (from last_activity sensor attributes) |
| `gear_uuid` | No* | UUID of the gear |
| `entity_id` | No* | Alternatively, select a gear sensor entity |

*Either `gear_uuid` or `entity_id` is required.

```yaml
action: garmin_connect.add_gear_to_activity
data:
  activity_id: 12345678901
  entity_id: sensor.garmin_connect_my_running_shoes
```

### garmin_connect.set_activity_name

Rename an activity, for example after the workout you had scheduled for that day. Nothing else on the activity changes. The sensors show the new name after the next update.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `activity_id` | Yes | Activity ID (from last_activity sensor attributes) |
| `name` | Yes | The new name |
| `entity_id` | No | Any Garmin Connect entity, to pick the account when more than one is configured |

```yaml
action: garmin_connect.set_activity_name
data:
  activity_id: 12345678901
  name: Progressive 8 km
```

### garmin_connect.add_dog_to_activity / garmin_connect.remove_dog_from_activity

Add dogs to an activity or remove them. Adding keeps the dogs already on the activity. Garmin does not expose dog names, only IDs; the Dogs sensor lists them.

To find a dog's ID, tag one activity with the dog in the Garmin Connect app, then read `dogProfileIds` in the attributes of the Last activities sensor.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `activity_id` | Yes | Activity ID (from last_activity sensor attributes) |
| `dog_id` | Yes | Garmin dog ID, or a list of IDs |
| `entity_id` | No | Any Garmin Connect entity, to pick the account when more than one is configured |

```yaml
action: garmin_connect.add_dog_to_activity
data:
  activity_id: 12345678901
  dog_id: [1001, 1002]
```

### Workouts

Create, change and schedule structured workouts so they show up on your watch. The actions take Garmin's own workout JSON (the same format as [python-garminconnect](https://github.com/cyberjunky/python-garminconnect)), as an object or a JSON string from a template. Workout IDs are in the `last_workouts` attributes of the Last workouts sensor; schedule IDs are the `id` of the entries in the `upcoming` attribute of the Next scheduled workout sensor.

| Action | Parameters | Response |
|--------|------------|----------|
| `garmin_connect.create_workout` | `workout`, optional `date` to schedule it right away | `workout_id`, plus `schedule_id` and `date` when scheduled |
| `garmin_connect.update_workout` | `workout_id`, `workout` (complete JSON; keeps ID and schedules) | – |
| `garmin_connect.delete_workout` | `workout_id` (also removes its calendar entries) | – |
| `garmin_connect.schedule_workout` | `workout_id`, `date` | `schedule_id`, `workout_id`, `date` |
| `garmin_connect.unschedule_workout` | `schedule_id` (keeps the workout) | – |
| `garmin_connect.get_workout` | `workout_id` (response only) | `workout_id`, `found`, `workout` (complete JSON; `found: false` and `workout: null` when Garmin returns no workout, e.g. it was deleted) |

All take an optional `entity_id` to pick the account.

```yaml
action: garmin_connect.create_workout
data:
  date: "{{ (now() + timedelta(days=1)).date() }}"
  workout:
    workoutName: "Easy 30 min"
    sportType: { sportTypeId: 1, sportTypeKey: running }
    workoutSegments:
      - segmentOrder: 1
        sportType: { sportTypeId: 1, sportTypeKey: running }
        workoutSteps:
          - type: ExecutableStepDTO
            stepOrder: 1
            stepType: { stepTypeId: 3, stepTypeKey: interval }
            endCondition: { conditionTypeId: 2, conditionTypeKey: time }
            endConditionValue: 1800
            targetType: { workoutTargetTypeId: 4, workoutTargetTypeKey: heart.rate.zone }
            zoneNumber: 2
response_variable: created
```

`update_workout` replaces the whole definition, so read the workout first and change only what you need:

```yaml
- action: garmin_connect.get_workout
  data:
    workout_id: 1234567890
  response_variable: current
- if: "{{ current.found }}"
  then:
    - action: garmin_connect.update_workout
      data:
        workout_id: 1234567890
        workout: "{{ dict(current.workout, workoutName='Easy 40 min') }}"
```

## Automation Examples

### Sync Withings scale data to Garmin

```yaml
alias: "Sync Withings to Garmin"
triggers:
  - trigger: state
    entity_id: sensor.withings_weight
conditions:
  - condition: numeric_state
    entity_id: sensor.withings_weight
    above: 40
    below: 200
actions:
  - action: garmin_connect.add_body_composition
    data:
      weight: "{{ states('sensor.withings_weight') }}"
      timestamp: "{{ now().isoformat() }}"
      bmi: "{{ (states('sensor.withings_weight') | float(0) / 1.72**2) | round(1) }}"
      bone_mass: "{{ states('sensor.withings_bone_mass') }}"
      muscle_mass: "{{ states('sensor.withings_muscle_mass') }}"
      percent_fat: "{{ states('sensor.withings_fat_ratio') }}"
```

### Auto-assign running shoes after a run

```yaml
alias: "Assign shoes to running activity"
triggers:
  - trigger: state
    entity_id: sensor.garmin_connect_last_activity
conditions:
  - condition: template
    value_template: "{{ state_attr('sensor.garmin_connect_last_activity', 'activityType') == 'running' }}"
actions:
  - action: garmin_connect.add_gear_to_activity
    data:
      activity_id: "{{ state_attr('sensor.garmin_connect_last_activity', 'activityId') }}"
      entity_id: sensor.garmin_connect_my_running_shoes
```

### Daily running distance template sensor

```yaml
template:
  - sensor:
      - name: "Today's Running Distance"
        unit_of_measurement: "km"
        state: >
          {% set today = now().strftime('%Y-%m-%d') %}
          {% set activities = state_attr('sensor.garmin_connect_last_activities', 'last_activities') | default([]) %}
          {% set running = namespace(total=0) %}
          {% for a in activities if a.activityType == 'running' and (a.startTime | as_datetime | as_local).strftime('%Y-%m-%d') == today %}
            {% set running.total = running.total + a.distance %}
          {% endfor %}
          {{ (running.total / 1000) | round(2) }}
```

## Migration from v1

If you're upgrading from an older version of this integration (which used the `garminconnect` / `garth` library), the integration will automatically:

1. **Migrate entity unique IDs** so your existing entity IDs are preserved (automations and dashboards keep working)
2. **Request re-authentication** since the authentication method has changed
3. **Entity naming** entities now have default prefix 'Garmin Connect' we try to convert them, you can change it afterwards, this may break automations and dashboards

After upgrading, go to **Settings** → **Devices & Services**, find Garmin Connect, and complete the re-authentication flow. If you have multiple Garmin accounts configured, each will prompt separately.

## Known Limitations

- **Cloud-based** — Requires internet connection; data depends on Garmin servers availability
- **Polling delay** — Data updates only when your device syncs to Garmin Connect and the integration polls
- **MFA sessions** — MFA sessions may expire, requiring re-authentication
- **Rate limiting** — Excessive polling may trigger Garmin's rate limits; minimum interval is 60 seconds
- **China region** — Users with `.cn` Garmin accounts can enable the "Use Garmin Connect China" option during setup or reconfiguration

## Troubleshooting

### Re-authentication required

1. Go to **Settings** → **Devices & Services**
2. Find Garmin Connect and click **Reconfigure**
3. Enter your credentials and MFA code if prompted

### Sensors show "unknown" or "unavailable"

- Check if your Garmin device has synced recently
- Verify the Garmin Connect website/app shows current data
- Not all data may be available depending on your Garmin device model
- Check Home Assistant logs for error messages

### Rate limit errors

If you see 429 or rate limit errors wait 5-30 minutes before reloading the integration

### Enable debug logging

```yaml
logger:
  default: info
  logs:
    custom_components.garmin_connect: debug
```

Or enable via the UI: **Settings** → **Devices & Services** → **Garmin Connect** → **Enable debug logging**.

![Enable Debug Logging](screenshots/enabledebug.png)

Then perform any steps to reproduce the issue and disable debug logging again. It will download the relevant log file automatically.

## Support This Project

If you find this integration useful, please consider supporting its development:

[![Donate via PayPal](https://img.shields.io/badge/Donate-PayPal-blue.svg?style=for-the-badge&logo=paypal)](https://www.paypal.me/cyberjunkynl/)
[![Sponsor on GitHub](https://img.shields.io/badge/Sponsor-GitHub-red.svg?style=for-the-badge&logo=github)](https://github.com/sponsors/cyberjunky)

- Star this repository
- [Report issues](https://github.com/cyberjunky/home-assistant-garmin_connect/issues)
- Share with other Home Assistant users

## Community

Questions, ideas or just want to chat? Join The Junkyard on Discord:

<a href="https://discord.gg/hUBQxRhJCU">
  <img src="https://raw.githubusercontent.com/cyberjunky/cyberjunky/main/assets/junkyard-discord.svg"
       alt="Join The Junkyard on Discord" width="600">
</a>

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.

---

[releases-shield]: https://img.shields.io/github/release/cyberjunky/home-assistant-garmin_connect.svg?style=for-the-badge
[releases]: https://github.com/cyberjunky/home-assistant-garmin_connect/releases
[commits-shield]: https://img.shields.io/github/commit-activity/y/cyberjunky/home-assistant-garmin_connect.svg?style=for-the-badge
[commits]: https://github.com/cyberjunky/home-assistant-garmin_connect/commits/main
[license-shield]: https://img.shields.io/github/license/cyberjunky/home-assistant-garmin_connect.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-cyberjunky-blue.svg?style=for-the-badge
