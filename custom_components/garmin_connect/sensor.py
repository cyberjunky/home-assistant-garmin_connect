"""Sensor platform for Garmin Connect."""

from __future__ import annotations

import datetime
import logging
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date as dt_date
from datetime import timedelta
from enum import StrEnum
from typing import Any, cast

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfMass,
    UnitOfPower,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import (
    BODY_BATTERY_CONTEXT,
    LATEST_HEART_RATE_CONTEXT,
    LIFETIME_CONTEXT,
    SOLAR_CONTEXT,
    YESTERDAY_CONTEXT,
    BaseGarminCoordinator,
    GarminConnectConfigEntry,
    GearCoordinator,
    TrainingCoordinator,
)
from .workout import steps_summary

# Coordinators do the polling; entities only read their data.
PARALLEL_UPDATES = 0


class CoordinatorType(StrEnum):
    """Enum for coordinator types."""

    CORE = "core"
    ACTIVITY = "activity"
    TRAINING = "training"
    BODY = "body"
    GOALS = "goals"
    GEAR = "gear"
    BLOOD_PRESSURE = "blood_pressure"
    MENSTRUAL = "menstrual"
    NUTRITION = "nutrition"
    MOVE_IQ = "move_iq"


@dataclass(frozen=True, kw_only=True)
class GarminConnectSensorEntityDescription(SensorEntityDescription):
    """Describes Garmin Connect sensor entity."""

    coordinator_type: CoordinatorType = CoordinatorType.CORE
    """Which coordinator provides data for this sensor."""

    value_fn: Callable[[dict[str, Any]], Any] | None = None
    """Function to extract value from coordinator data (overrides key lookup)."""

    attributes_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    """Function to extract extra state attributes from coordinator data."""

    preserve_value: bool = False
    """Retain last known value when API returns None (weight, sleep at midnight, etc)."""

    coordinator_context: str | None = None
    """Coordinator context; lets the coordinator skip data no enabled sensor uses."""

    available_fn: Callable[[dict[str, Any]], bool] | None = None
    """Return False when the coordinator data can't provide this sensor."""

    daily_total: bool = False
    """A total for the current day that can also go down (e.g. a deleted meal).

    Uses state class TOTAL with last_reset at the start of the data's day.
    TOTAL_INCREASING would read any drop of more than 10% as a meter reset and
    add the whole new value to the long-term sum again.
    """


_LOGGER = logging.getLogger(__name__)

# Garmin's own words for "no value"; they map to an unknown state, not an option.
_ENUM_NO_VALUE = frozenset({"none", "unknown", "no_value"})
_reported_enum_values: set[tuple[str, str]] = set()


def _enum_slug(value: Any) -> str | None:
    """Return a Garmin label as an option slug ("No Status" -> "no_status")."""
    if not isinstance(value, str) or not value.strip():
        return None
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_") or None


def _enum_state(key: str, value: Any, options: tuple[str, ...]) -> str | None:
    """Normalize a Garmin label to one of an ENUM sensor's options.

    "No Status", "NO_STATUS" and "no status" all become "no_status". A label
    that isn't a known option is logged once and reported as unknown, since
    Home Assistant refuses an ENUM state outside its options.
    """
    state = _enum_slug(value)
    if state is None:
        return None
    if state in options:
        return state
    if state not in _ENUM_NO_VALUE and (key, state) not in _reported_enum_values:
        _reported_enum_values.add((key, state))
        _LOGGER.warning(
            "Unknown %s value %r from Garmin Connect; please report it so it can be added",
            key,
            value,
        )
    return None


HRV_STATUS_OPTIONS = ("balanced", "unbalanced", "low", "poor")
STRESS_QUALIFIER_OPTIONS = ("calm", "balanced", "stressful", "very_stressful")
TRAINING_STATUS_OPTIONS = (
    "peaking",
    "productive",
    "maintaining",
    "recovery",
    "unproductive",
    "detraining",
    "overreaching",
    "strained",
    "paused",
    "no_status",
)
MENSTRUAL_PHASE_OPTIONS = ("menstruation", "follicular", "ovulation", "luteal")


def _stress_qualifier_state(value: Any) -> str | None:
    """Map Garmin's stress qualifier to an option.

    Garmin sends a *_AWAKE variant (e.g. STRESSFUL_AWAKE) for some days;
    it is the same level, so it maps to the base option.
    """
    slug = _enum_slug(value)
    if slug is not None:
        slug = slug.removesuffix("_awake")
    return _enum_state("stress qualifier", slug, STRESS_QUALIFIER_OPTIONS)


def _humanize(value: Any) -> Any:
    """Turn a Garmin constant like "STAGE_1_HIGH" into "Stage 1 high"."""
    if not isinstance(value, str) or not value.strip():
        return value
    return value.strip().replace("_", " ").capitalize()


# ── CORE coordinator sensors ─────────────────────────────────────────────────
# Keys match ha_garmin.fetch_core_data() output (incl. _add_computed_fields).

# Activity & Steps Sensors
ACTIVITY_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="totalSteps",
        translation_key="total_steps",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement="steps",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="dailyStepGoal",
        translation_key="daily_step_goal",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="steps",
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdaySteps",
        translation_key="yesterday_steps",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="steps",
    ),
    GarminConnectSensorEntityDescription(
        key="weeklyStepAvg",
        translation_key="weekly_step_avg",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="steps",
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayDistance",
        translation_key="yesterday_distance",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="weeklyDistanceAvg",
        translation_key="weekly_distance_avg",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="totalDistanceMeters",
        translation_key="total_distance",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.METERS,
        preserve_value=True,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="floorsAscended",
        translation_key="floors_ascended",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement="floors",
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="floorsDescended",
        translation_key="floors_descended",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement="floors",
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="userFloorsAscendedGoal",
        translation_key="floors_ascended_goal",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="floors",
        suggested_display_precision=0,
    ),
)

# Calories & Nutrition Sensors
CALORIES_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="totalKilocalories",
        translation_key="total_calories",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="activeKilocalories",
        translation_key="active_calories",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="bmrKilocalories",
        translation_key="bmr_calories",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="burnedKilocalories",
        translation_key="burned_calories",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="consumedKilocalories",
        translation_key="consumed_calories",
        state_class=SensorStateClass.TOTAL,
        daily_total=True,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="remainingKilocalories",
        translation_key="remaining_calories",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
    ),
)

# Heart Rate Sensors
HEART_RATE_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    # Newest sample Garmin has, i.e. from the last watch sync: not live heart
    # rate. Opt-in: it costs a request per new sync.
    GarminConnectSensorEntityDescription(
        key="latestHeartRate",
        translation_key="latest_heart_rate",
        coordinator_context=LATEST_HEART_RATE_CONTEXT,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
        attributes_fn=lambda data: (
            {"measurement_time": data["latestHeartRateTime"]}
            if data.get("latestHeartRateTime")
            else {}
        ),
    ),
    GarminConnectSensorEntityDescription(
        key="restingHeartRate",
        translation_key="resting_heart_rate",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
    ),
    GarminConnectSensorEntityDescription(
        key="maxHeartRate",
        translation_key="max_heart_rate",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
    ),
    GarminConnectSensorEntityDescription(
        key="minHeartRate",
        translation_key="min_heart_rate",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
    ),
    GarminConnectSensorEntityDescription(
        key="lastSevenDaysAvgRestingHeartRate",
        translation_key="last_7_days_avg_resting_heart_rate",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
    ),
)

# Stress Sensors — ha_garmin computes *Minutes from *Duration seconds
STRESS_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="averageStressLevel",
        translation_key="avg_stress_level",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="level",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="maxStressLevel",
        translation_key="max_stress_level",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="level",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="stressQualifierText",
        translation_key="stress_qualifier",
        device_class=SensorDeviceClass.ENUM,
        options=list(STRESS_QUALIFIER_OPTIONS),
        value_fn=lambda data: _stress_qualifier_state(data.get("stressQualifierText")),
    ),
    GarminConnectSensorEntityDescription(
        key="stressMinutes",
        translation_key="total_stress_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="restStressMinutes",
        translation_key="rest_stress_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="activityStressMinutes",
        translation_key="activity_stress_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="lowStressMinutes",
        translation_key="low_stress_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="mediumStressMinutes",
        translation_key="medium_stress_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="highStressMinutes",
        translation_key="high_stress_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
)

# Garmin's sleepScores breakdown: each component carries a qualifier
# (EXCELLENT/GOOD/FAIR/POOR) and the range Garmin considers optimal.
_SLEEP_SCORE_COMPONENTS: dict[str, str] = {
    "totalDuration": "duration",
    "stress": "stress",
    "awakeCount": "awakenings",
    "restlessness": "restlessness",
    "remPercentage": "rem",
    "lightPercentage": "light",
    "deepPercentage": "deep",
}


def _qualifier(component: dict[str, Any]) -> str | None:
    """Lower-cased qualifier of one sleep score component, or None."""
    qualifier = component.get("qualifierKey")
    return qualifier.lower() if isinstance(qualifier, str) else None


def _sleep_score_attributes(data: dict[str, Any]) -> dict[str, Any]:
    """Qualifiers for the sleep score and its components, plus Garmin's feedback keys."""
    scores = data.get("sleepScores") or {}
    if not scores:
        return {}
    attributes: dict[str, Any] = {
        "qualifier": _qualifier(scores.get("overall") or {}),
    }
    for garmin_key, name in _SLEEP_SCORE_COMPONENTS.items():
        component = scores.get(garmin_key) or {}
        attributes[f"{name}_qualifier"] = _qualifier(component)
        if (value := component.get("value")) is not None:
            attributes[f"{name}_percentage"] = value
    attributes["feedback"] = data.get("sleepScoreFeedback")
    attributes["insight"] = data.get("sleepScoreInsight")
    attributes["personalized_insight"] = data.get("sleepScorePersonalizedInsight")
    return attributes


def _sleep_stress_attributes(data: dict[str, Any]) -> dict[str, Any]:
    """Qualifier and optimal range Garmin scores the sleep stress against, plus the samples."""
    stress = (data.get("sleepScores") or {}).get("stress") or {}
    attributes: dict[str, Any] = {}
    if stress:
        attributes = {
            "qualifier": _qualifier(stress),
            "optimal_start": stress.get("optimalStart"),
            "optimal_end": stress.get("optimalEnd"),
        }
    if samples := data.get("sleepStress"):
        attributes["sleep_stress"] = samples
    return attributes


# Sleep Sensors — ha_garmin computes *Minutes from *Seconds
SLEEP_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="sleepNeed",
        translation_key="sleep_need",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="bedtime",
        translation_key="bedtime",
        device_class=SensorDeviceClass.TIMESTAMP,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="optimalBedtime",
        translation_key="optimal_bedtime",
        device_class=SensorDeviceClass.TIMESTAMP,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="wakeTime",
        translation_key="wake_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="optimalWakeTime",
        translation_key="optimal_wake_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="sleepingMinutes",
        translation_key="sleeping_time",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="sleepTimeMinutes",
        translation_key="total_sleep_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="measurableAsleepDurationMinutes",
        translation_key="sleep_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="measurableAwakeDurationMinutes",
        translation_key="awake_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="sleepScore",
        translation_key="sleep_score",
        state_class=SensorStateClass.MEASUREMENT,
        preserve_value=True,
        attributes_fn=lambda data: _sleep_score_attributes(data),
    ),
    GarminConnectSensorEntityDescription(
        key="avgSleepStress",
        translation_key="avg_sleep_stress",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="level",
        preserve_value=True,
        attributes_fn=lambda data: _sleep_stress_attributes(data),
    ),
    GarminConnectSensorEntityDescription(
        key="awakeCount",
        translation_key="sleep_awakenings",
        state_class=SensorStateClass.MEASUREMENT,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="restlessMomentsCount",
        translation_key="sleep_restless_moments",
        state_class=SensorStateClass.MEASUREMENT,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="avgSleepHeartRate",
        translation_key="avg_sleep_heart_rate",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="sleepBodyBatteryChange",
        translation_key="sleep_body_battery_change",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="deepSleepMinutes",
        translation_key="deep_sleep",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="lightSleepMinutes",
        translation_key="light_sleep",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="remSleepMinutes",
        translation_key="rem_sleep",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="awakeSleepMinutes",
        translation_key="awake_sleep",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="napTimeMinutes",
        translation_key="nap_time",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="unmeasurableSleepMinutes",
        translation_key="unmeasurable_sleep",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
)


def _body_battery_attributes(data: dict[str, Any]) -> dict[str, Any]:
    """Garmin's level and feedback keys for the Body Battery, plus the day's samples."""
    attributes: dict[str, Any] = {}
    if event := data.get("bodyBatteryDynamicFeedbackEvent"):
        attributes = {
            "level": _enum_slug(event.get("bodyBatteryLevel")),
            "feedback": event.get("feedbackShortType"),
            "feedback_long": event.get("feedbackLongType"),
            "feedback_timestamp": event.get("eventTimestamp"),
        }
    if samples := data.get("bodyBatteryTimeline"):
        attributes["timeline"] = samples
    return attributes


# Body Battery Sensors
BODY_BATTERY_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="bodyBatteryMostRecentValue",
        translation_key="body_battery_most_recent",
        coordinator_context=BODY_BATTERY_CONTEXT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        attributes_fn=_body_battery_attributes,
    ),
    GarminConnectSensorEntityDescription(
        key="bodyBatteryHighestValue",
        translation_key="body_battery_highest",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="bodyBatteryLowestValue",
        translation_key="body_battery_lowest",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="bodyBatteryChargedValue",
        translation_key="body_battery_charged",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="bodyBatteryDrainedValue",
        translation_key="body_battery_drained",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=PERCENTAGE,
    ),
)

# Intensity & Activity Time Sensors — ha_garmin computes *Minutes from *Seconds
INTENSITY_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="activeMinutes",
        translation_key="active_time",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="highlyActiveMinutes",
        translation_key="highly_active_time",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="sedentaryMinutes",
        translation_key="sedentary_time",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="moderateIntensityMinutes",
        translation_key="moderate_intensity",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="vigorousIntensityMinutes",
        translation_key="vigorous_intensity",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="intensityMinutesGoal",
        translation_key="intensity_goal",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="totalIntensityMinutes",
        translation_key="total_intensity_minutes",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        attributes_fn=lambda data: {
            "moderate_minutes": data.get("moderateIntensityMinutes"),
            "vigorous_minutes": data.get("vigorousIntensityMinutes"),
            "goal": data.get("intensityMinutesGoal"),
        },
    ),
)

# SPO2 & Respiration Sensors
HEALTH_MONITORING_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="averageSpo2",
        translation_key="avg_spo2",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="lowestSpo2",
        translation_key="lowest_spo2",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="latestSpo2",
        translation_key="latest_spo2",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="latestSpo2ReadingTime",
        translation_key="latest_spo2_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    GarminConnectSensorEntityDescription(
        key="highestRespirationValue",
        translation_key="highest_respiration",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="brpm",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="lowestRespirationValue",
        translation_key="lowest_respiration",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="brpm",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="latestRespirationValue",
        translation_key="latest_respiration",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="brpm",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="latestRespirationTime",
        translation_key="latest_respiration_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    GarminConnectSensorEntityDescription(
        key="avgSleepRespirationValue",
        translation_key="avg_sleep_respiration",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="brpm",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        # Change from the wearer's baseline, not an absolute temperature,
        # hence TEMPERATURE_DELTA (converts 0.2 °C to 0.36 °F, not 32.36 °F).
        key="avgSkinTempDeviationC",
        translation_key="skin_temp_change",
        device_class=SensorDeviceClass.TEMPERATURE_DELTA,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        preserve_value=True,
        attributes_fn=lambda data: {
            "calibration_days": data.get("skinTempCalibrationDays"),
        },
    ),
    GarminConnectSensorEntityDescription(
        key="averageMonitoringEnvironmentAltitude",
        translation_key="avg_altitude",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=0,
    ),
)

# Additional Heart Rate Sensors
ADDITIONAL_HEART_RATE_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="minAvgHeartRate",
        translation_key="min_avg_heart_rate",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
    ),
    GarminConnectSensorEntityDescription(
        key="maxAvgHeartRate",
        translation_key="max_avg_heart_rate",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
    ),
    GarminConnectSensorEntityDescription(
        key="abnormalHeartRateAlertsCount",
        translation_key="abnormal_hr_alerts",
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
)

# Stress percentage sensors
STRESS_PERCENTAGE_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="stressPercentage",
        translation_key="stress_percentage",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="restStressPercentage",
        translation_key="rest_stress_percentage",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="activityStressPercentage",
        translation_key="activity_stress_percentage",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="uncategorizedStressPercentage",
        translation_key="uncategorized_stress_percentage",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="lowStressPercentage",
        translation_key="low_stress_percentage",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="mediumStressPercentage",
        translation_key="medium_stress_percentage",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="highStressPercentage",
        translation_key="high_stress_percentage",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
)

# Additional stress duration sensor
ADDITIONAL_STRESS_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="uncategorizedStressMinutes",
        translation_key="uncategorized_stress_duration",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
)

# Additional distance sensors
ADDITIONAL_DISTANCE_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="floorsAscendedInMeters",
        translation_key="floors_ascended_distance",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="floorsDescendedInMeters",
        translation_key="floors_descended_distance",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=0,
    ),
)

# Wellness sensors
WELLNESS_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="wellnessStartTime",
        translation_key="wellness_start_time",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    GarminConnectSensorEntityDescription(
        key="wellnessEndTime",
        translation_key="wellness_end_time",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    GarminConnectSensorEntityDescription(
        key="wellnessDistanceMeters",
        translation_key="wellness_distance",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.METERS,
        preserve_value=True,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="wellnessActiveKilocalories",
        translation_key="wellness_active_calories",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="wellnessKilocalories",
        translation_key="wellness_calories",
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
    ),
)

# Sync Sensors
SYNC_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="lastSyncTimestamp",
        translation_key="last_synced",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)

# Yesterday's final daily summary, so a day isn't lost when the watch only
# uploads after midnight. Disabled by default: CoreCoordinator only fetches it
# (one extra call per new watch sync) while one of these is enabled.
YESTERDAY_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="yesterdayAverageStressLevel",
        translation_key="yesterday_avg_stress_level",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="level",
        attributes_fn=lambda data: {"date": data.get("yesterdayDate")},
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayMaxStressLevel",
        translation_key="yesterday_max_stress_level",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="level",
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayStressMinutes",
        translation_key="yesterday_stress_duration",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayHighStressMinutes",
        translation_key="yesterday_high_stress_duration",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayRestMinutes",
        translation_key="yesterday_rest_stress_duration",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayBodyBatteryHighest",
        translation_key="yesterday_body_battery_highest",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayBodyBatteryLowest",
        translation_key="yesterday_body_battery_lowest",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayBodyBatteryCharged",
        translation_key="yesterday_body_battery_charged",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayBodyBatteryDrained",
        translation_key="yesterday_body_battery_drained",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayRestingHeartRate",
        translation_key="yesterday_resting_heart_rate",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayIntensityMinutes",
        translation_key="yesterday_intensity_minutes",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        attributes_fn=lambda data: {
            "moderate": data.get("yesterdayModerateIntensityMinutes"),
            "vigorous": data.get("yesterdayVigorousIntensityMinutes"),
        },
    ),
    GarminConnectSensorEntityDescription(
        key="yesterdayActiveCalories",
        translation_key="yesterday_active_calories",
        coordinator_context=YESTERDAY_CONTEXT,
        entity_registry_enabled_default=False,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
    ),
)

# All CORE sensor descriptions
CORE_SENSOR_DESCRIPTIONS: tuple[GarminConnectSensorEntityDescription, ...] = (
    *YESTERDAY_SENSORS,
    *ACTIVITY_SENSORS,
    *CALORIES_SENSORS,
    *HEART_RATE_SENSORS,
    *ADDITIONAL_HEART_RATE_SENSORS,
    *STRESS_SENSORS,
    *ADDITIONAL_STRESS_SENSORS,
    *STRESS_PERCENTAGE_SENSORS,
    *SLEEP_SENSORS,
    *BODY_BATTERY_SENSORS,
    *INTENSITY_SENSORS,
    *HEALTH_MONITORING_SENSORS,
    *ADDITIONAL_DISTANCE_SENSORS,
    *WELLNESS_SENSORS,
    *SYNC_SENSORS,
)


# ── ACTIVITY coordinator sensors ──────────────────────────────────────────────
# Data from ha_garmin.fetch_activity_data()

ACTIVITY_TRACKING_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="lastActivity",
        translation_key="last_activity",
        coordinator_type=CoordinatorType.ACTIVITY,
        value_fn=lambda data: (data.get("lastActivity") or {}).get("activityName"),
        attributes_fn=lambda data: {
            k: v
            for k, v in (data.get("lastActivity") or {}).items()
            if k not in ("polyline", "hasPolyline")
        },
    ),
    GarminConnectSensorEntityDescription(
        key="lastActivityRoute",
        translation_key="last_activity_route",
        coordinator_type=CoordinatorType.ACTIVITY,
        value_fn=lambda data: len((data.get("lastActivity") or {}).get("polyline") or []),
        attributes_fn=lambda data: {
            "polyline": (data.get("lastActivity") or {}).get("polyline") or [],
            "has_polyline": (data.get("lastActivity") or {}).get("hasPolyline", False),
            "activity_name": (data.get("lastActivity") or {}).get("activityName"),
        },
    ),
    GarminConnectSensorEntityDescription(
        key="lastActivities",
        translation_key="last_activities",
        coordinator_type=CoordinatorType.ACTIVITY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: _count_recent_activities(data),
        attributes_fn=lambda data: {
            "last_activities": sorted(
                data.get("lastActivities") or [],
                key=lambda x: x.get("activityId", 0),
            )[-10:]
        },
    ),
    GarminConnectSensorEntityDescription(
        key="dogs",
        translation_key="dogs",
        coordinator_type=CoordinatorType.ACTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: len(data.get("dogs") or []),
        attributes_fn=lambda data: {"dogs": data.get("dogs") or []},
    ),
    GarminConnectSensorEntityDescription(
        key="lastWorkout",
        translation_key="last_workout",
        coordinator_type=CoordinatorType.ACTIVITY,
        value_fn=lambda data: (data.get("lastWorkout") or {}).get("workoutName"),
        attributes_fn=lambda data: data.get("lastWorkout") or {},
    ),
    GarminConnectSensorEntityDescription(
        key="lastWorkouts",
        translation_key="last_workouts",
        coordinator_type=CoordinatorType.ACTIVITY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.get("workouts") or []),
        attributes_fn=lambda data: {
            "last_workouts": (data.get("workouts") or [])[-10:],
        },
    ),
    GarminConnectSensorEntityDescription(
        key="todayScheduledWorkout",
        translation_key="today_scheduled_workout",
        coordinator_type=CoordinatorType.ACTIVITY,
        value_fn=lambda data: (data.get("todayScheduledWorkout") or {}).get("title"),
        attributes_fn=lambda data: _scheduled_workout_attributes(
            data.get("todayScheduledWorkout") or {}
        ),
    ),
    GarminConnectSensorEntityDescription(
        key="nextScheduledWorkout",
        translation_key="next_scheduled_workout",
        coordinator_type=CoordinatorType.ACTIVITY,
        value_fn=lambda data: (data.get("nextScheduledWorkout") or {}).get("title"),
        attributes_fn=lambda data: {
            **_scheduled_workout_attributes(data.get("nextScheduledWorkout") or {}),
            "upcoming": [
                _scheduled_workout_attributes(w) for w in data.get("scheduledWorkouts") or []
            ],
        },
    ),
    GarminConnectSensorEntityDescription(
        key="trainingPlanGoalEvent",
        translation_key="training_plan_goal_event",
        coordinator_type=CoordinatorType.ACTIVITY,
        value_fn=lambda data: (data.get("trainingPlanGoalEvent") or {}).get("eventName"),
        attributes_fn=lambda data: _goal_event_attributes(data.get("trainingPlanGoalEvent") or {}),
    ),
    GarminConnectSensorEntityDescription(
        key="upcomingEvents",
        translation_key="upcoming_events",
        coordinator_type=CoordinatorType.ACTIVITY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.get("upcomingEvents") or []),
        attributes_fn=lambda data: {
            "events": [_goal_event_attributes(e) for e in data.get("upcomingEvents") or []],
        },
    ),
)


def _scheduled_workout_attributes(workout: dict[str, Any]) -> dict[str, Any]:
    """The workout as ha-garmin returns it, plus one readable line per step."""
    if not workout.get("workoutSteps"):
        return workout
    return {**workout, "steps_summary": steps_summary(workout)}


def _goal_event_attributes(event: dict[str, Any]) -> dict[str, Any]:
    """Expose the goal event plus a countdown to its date.

    Garmin gives the race date only; the countdown is what dashboards and
    automations mostly want, so it's computed here (in the HA time zone)
    instead of in every template.
    """
    if not event:
        return {}
    days_until = None
    try:
        days_until = (dt_date.fromisoformat(event["date"]) - dt_util.now().date()).days
    except KeyError, TypeError, ValueError:
        pass
    return {**event, "days_until_event": days_until}


# ── TRAINING coordinator sensors ──────────────────────────────────────────────
# Data from ha_garmin.fetch_training_data()

TRAINING_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="enduranceScore",
        translation_key="endurance_score",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: (data.get("enduranceScore") or {}).get("overallScore"),
        attributes_fn=lambda data: {
            k: v for k, v in (data.get("enduranceScore") or {}).items() if k != "overallScore"
        },
    ),
    GarminConnectSensorEntityDescription(
        key="hillScore",
        translation_key="hill_score",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: (data.get("hillScore") or {}).get("overallScore"),
        attributes_fn=lambda data: {
            k: v for k, v in (data.get("hillScore") or {}).items() if k != "overallScore"
        },
    ),
    GarminConnectSensorEntityDescription(
        key="trainingReadiness",
        translation_key="training_readiness",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda data: (data.get("trainingReadiness") or {}).get("score"),
        attributes_fn=lambda data: data.get("trainingReadiness") or {},
    ),
    GarminConnectSensorEntityDescription(
        key="recoveryTime",
        translation_key="recovery_time",
        coordinator_type=CoordinatorType.TRAINING,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        value_fn=lambda data: (data.get("trainingReadiness") or {}).get("recoveryTime"),
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="trainingStatus",
        translation_key="training_status",
        coordinator_type=CoordinatorType.TRAINING,
        device_class=SensorDeviceClass.ENUM,
        options=list(TRAINING_STATUS_OPTIONS),
        value_fn=lambda data: _enum_state(
            "training status", data.get("trainingStatusPhrase"), TRAINING_STATUS_OPTIONS
        ),
        attributes_fn=lambda data: data.get("trainingStatus") or {},
    ),
    GarminConnectSensorEntityDescription(
        key="morningTrainingReadiness",
        translation_key="morning_training_readiness",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda data: (data.get("morningTrainingReadiness") or {}).get("score"),
        attributes_fn=lambda data: {
            "level": (data.get("morningTrainingReadiness") or {}).get("level"),
            "sleep_score": (data.get("morningTrainingReadiness") or {}).get("sleepScore"),
            "recovery_score": (data.get("morningTrainingReadiness") or {}).get("recoveryScore"),
            "hrv_status": (data.get("morningTrainingReadiness") or {}).get("hrvStatus"),
            "acuteLoad": (data.get("morningTrainingReadiness") or {}).get("acuteLoad"),
        },
    ),
    GarminConnectSensorEntityDescription(
        key="lactateThresholdHeartRate",
        translation_key="lactate_threshold_hr",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="bpm",
        # Garmin API returns "hearRate" (typo), ha_garmin merges the list into a flat dict
        value_fn=lambda data: (data.get("lactateThreshold") or {}).get("hearRate"),
        attributes_fn=lambda data: data.get("lactateThreshold") or {},
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="lactateThresholdSpeed",
        translation_key="lactate_threshold_speed",
        coordinator_type=CoordinatorType.TRAINING,
        device_class=SensorDeviceClass.SPEED,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND,
        suggested_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        suggested_display_precision=1,
        value_fn=lambda data: (data.get("lactateThreshold") or {}).get("speed"),
        attributes_fn=lambda data: data.get("lactateThreshold") or {},
        preserve_value=True,
    ),
    # HRV — ha_garmin flattens hrvStatus from _get_hrv_data_raw via _add_computed_fields
    GarminConnectSensorEntityDescription(
        key="hrvStatusText",
        translation_key="hrv_status",
        coordinator_type=CoordinatorType.TRAINING,
        device_class=SensorDeviceClass.ENUM,
        options=list(HRV_STATUS_OPTIONS),
        value_fn=lambda data: _enum_state(
            "HRV status", data.get("hrvStatusText"), HRV_STATUS_OPTIONS
        ),
        attributes_fn=lambda data: {
            k: v for k, v in (data.get("hrvStatus") or {}).items() if k != "status"
        },
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="hrvWeeklyAvg",
        translation_key="hrv_weekly_avg",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="ms",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="hrvLastNightAvg",
        translation_key="hrv_last_night_avg",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="ms",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="hrvLastNight5MinHigh",
        translation_key="hrv_last_night_5min_high",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="ms",
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="hrvBaselineLowUpper",
        translation_key="hrv_baseline",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="ms",
        attributes_fn=lambda data: (data.get("hrvStatus") or {}).get("baseline") or {},
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="vo2Max",
        translation_key="vo2_max",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="mL/(kg·min)",
        value_fn=lambda data: data.get("vo2MaxValue"),
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="vo2MaxCycling",
        translation_key="vo2_max_cycling",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="mL/(kg·min)",
        value_fn=lambda data: data.get("vo2MaxCyclingValue"),
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="heatAcclimation",
        translation_key="heat_acclimation",
        coordinator_type=CoordinatorType.TRAINING,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda data: data.get("heatAcclimationPercentage"),
        attributes_fn=lambda data: {"trend": data.get("heatAcclimationTrend")},
    ),
    GarminConnectSensorEntityDescription(
        key="altitudeAcclimation",
        translation_key="altitude_acclimation",
        coordinator_type=CoordinatorType.TRAINING,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=0,
        value_fn=lambda data: data.get("altitudeAcclimation"),
        attributes_fn=lambda data: {
            "trend": data.get("altitudeAcclimationTrend"),
            "current_altitude": data.get("currentAltitude"),
        },
    ),
)


# ── BODY coordinator sensors ──────────────────────────────────────────────────
# Data from ha_garmin.fetch_body_data()
# ha_garmin computes weightKg, boneMassKg, muscleMassKg via _add_computed_fields


def _weigh_in_attributes(data: dict[str, Any]) -> dict[str, Any]:
    """Return the time of the weigh-in from its UTC epoch milliseconds."""
    timestamp_gmt = data.get("timestampGMT")
    if isinstance(timestamp_gmt, bool) or not isinstance(timestamp_gmt, int | float):
        return {}
    try:
        return {"measurement_time": dt_util.utc_from_timestamp(timestamp_gmt / 1000)}
    except OverflowError, OSError, ValueError:
        return {}


BODY_COMPOSITION_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="weightKg",
        translation_key="weight",
        coordinator_type=CoordinatorType.BODY,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        preserve_value=True,
        attributes_fn=_weigh_in_attributes,
    ),
    GarminConnectSensorEntityDescription(
        key="bmi",
        translation_key="bmi",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="BMI",
        preserve_value=True,
        suggested_display_precision=1,
    ),
    GarminConnectSensorEntityDescription(
        key="bodyFat",
        translation_key="body_fat",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="bodyWater",
        translation_key="body_water",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="boneMassKg",
        translation_key="bone_mass",
        coordinator_type=CoordinatorType.BODY,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="muscleMassKg",
        translation_key="muscle_mass",
        coordinator_type=CoordinatorType.BODY,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        preserve_value=True,
    ),
)

HYDRATION_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="valueInML",
        translation_key="hydration",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="goalInML",
        translation_key="hydration_goal",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="dailyAverageInML",
        translation_key="hydration_daily_average",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="sweatLossInML",
        translation_key="hydration_sweat_loss",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="activityIntakeInML",
        translation_key="hydration_activity_intake",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
        suggested_display_precision=0,
    ),
)

FITNESS_AGE_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="chronologicalAge",
        translation_key="chronological_age",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.YEARS,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="fitnessAge",
        translation_key="fitness_age",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.YEARS,
        suggested_display_precision=1,
    ),
    GarminConnectSensorEntityDescription(
        key="achievableFitnessAge",
        translation_key="achievable_fitness_age",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.YEARS,
        suggested_display_precision=1,
    ),
    GarminConnectSensorEntityDescription(
        key="previousFitnessAge",
        translation_key="previous_fitness_age",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.YEARS,
        suggested_display_precision=1,
    ),
    GarminConnectSensorEntityDescription(
        key="vigorousDaysAvg",
        translation_key="vigorous_days_avg",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="days",
        suggested_display_precision=1,
        value_fn=lambda data: _fitness_age_component(data, "vigorousDaysAvg").get("value"),
        attributes_fn=lambda data: _fitness_age_component_attributes(data, "vigorousDaysAvg"),
    ),
    GarminConnectSensorEntityDescription(
        key="vigorousMinutesAvg",
        translation_key="vigorous_minutes_avg",
        coordinator_type=CoordinatorType.BODY,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=lambda data: _fitness_age_component(data, "vigorousMinutesAvg").get("value"),
        attributes_fn=lambda data: _fitness_age_component_attributes(data, "vigorousMinutesAvg"),
    ),
    GarminConnectSensorEntityDescription(
        key="metabolicAge",
        translation_key="metabolic_age",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.YEARS,
        preserve_value=True,
        suggested_display_precision=0,
    ),
    GarminConnectSensorEntityDescription(
        key="physiqueRating",
        translation_key="physique_rating",
        coordinator_type=CoordinatorType.BODY,
        state_class=SensorStateClass.MEASUREMENT,
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="visceralFat",
        translation_key="visceral_fat",
        coordinator_type=CoordinatorType.BODY,
        # Garmin reports a visceral fat rating (1-59), not a percentage.
        state_class=SensorStateClass.MEASUREMENT,
        preserve_value=True,
    ),
)


def _fitness_age_component(data: dict[str, Any], name: str) -> dict[str, Any]:
    """Return one Fitness Age factor from fitness-age's components block."""
    component = (data.get("components") or {}).get(name)
    return component if isinstance(component, dict) else {}


def _fitness_age_component_attributes(data: dict[str, Any], name: str) -> dict[str, Any]:
    """Garmin's target for a Fitness Age factor and what reaching it is worth.

    Vigorous days/minutes are weekly averages over numOfWeeksForIm weeks.
    """
    component = _fitness_age_component(data, name)
    if not component:
        return {}
    return {
        "target": component.get("targetValue"),
        "potential_fitness_age": component.get("potentialAge"),
        "weeks_averaged": component.get("numOfWeeksForIm"),
        "stale": component.get("stale"),
    }


def _lifetime_totals_shown(data: dict[str, Any]) -> bool:
    """False while the Garmin profile hides lifetime totals (a Repairs issue explains)."""
    return not data.get("lifetimeTotalsHidden")


# ── GOALS coordinator sensors ─────────────────────────────────────────────────
# Data from ha_garmin.fetch_goals_data()

GOALS_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="badges",
        translation_key="badges",
        coordinator_type=CoordinatorType.GOALS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.get("badges", [])),
        attributes_fn=lambda data: {
            "badges": [
                {
                    "name": b.get("badgeName"),
                    "points": b.get("badgePoints"),
                    "earned_date": (b.get("badgeEarnedDate") or "")[:10] or None,
                    "times_earned": b.get("badgeEarnedNumber"),
                    "uuid": b.get("badgeUuid"),
                    "key": b.get("badgeKey"),
                    "category_id": b.get("badgeCategoryId"),
                    "difficulty_id": b.get("badgeDifficultyId"),
                    "type_ids": b.get("badgeTypeIds"),
                }
                for b in sorted(
                    data.get("badges", []),
                    key=lambda x: x.get("badgeEarnedDate") or "",
                    reverse=True,
                )[:10]
            ],
        },
    ),
    GarminConnectSensorEntityDescription(
        key="userPoints",
        translation_key="user_points",
        coordinator_type=CoordinatorType.GOALS,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    GarminConnectSensorEntityDescription(
        key="userLevel",
        translation_key="user_level",
        coordinator_type=CoordinatorType.GOALS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    GarminConnectSensorEntityDescription(
        key="lifetimeSteps",
        translation_key="lifetime_steps",
        coordinator_context=LIFETIME_CONTEXT,
        entity_registry_enabled_default=False,
        available_fn=_lifetime_totals_shown,
        coordinator_type=CoordinatorType.GOALS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement="steps",
        value_fn=lambda data: (data.get("lifetimeTotals") or {}).get("totalSteps"),
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="lifetimeDistance",
        translation_key="lifetime_distance",
        coordinator_context=LIFETIME_CONTEXT,
        entity_registry_enabled_default=False,
        available_fn=_lifetime_totals_shown,
        coordinator_type=CoordinatorType.GOALS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=0,
        value_fn=lambda data: (data.get("lifetimeTotals") or {}).get("totalDistance"),
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="lifetimeCalories",
        translation_key="lifetime_calories",
        coordinator_context=LIFETIME_CONTEXT,
        entity_registry_enabled_default=False,
        available_fn=_lifetime_totals_shown,
        coordinator_type=CoordinatorType.GOALS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
        value_fn=lambda data: (data.get("lifetimeTotals") or {}).get("totalCalories"),
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="lifetimeActiveDays",
        translation_key="lifetime_active_days",
        coordinator_context=LIFETIME_CONTEXT,
        entity_registry_enabled_default=False,
        available_fn=_lifetime_totals_shown,
        coordinator_type=CoordinatorType.GOALS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement="days",
        value_fn=lambda data: (data.get("lifetimeTotals") or {}).get("totalActiveDays"),
        preserve_value=True,
    ),
    GarminConnectSensorEntityDescription(
        key="activeGoals",
        translation_key="active_goals",
        coordinator_type=CoordinatorType.GOALS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.get("activeGoals", [])),
        attributes_fn=lambda data: {
            "goals": [
                {
                    "name": g.get("name"),
                    "type": g.get("type"),
                    "target_distance": g.get("distanceInMeters"),
                    "target_duration": g.get("durationInSeconds"),
                    "target_calories": g.get("caloriesInKiloCalories"),
                    "target_activities": g.get("numberOfActivities"),
                    "progress_percent": (g.get("progress") or {}).get("percent"),
                    "start_date": g.get("startDate"),
                    "end_date": g.get("endDate"),
                    "activity_type": g.get("activityType"),
                    "period": g.get("period"),
                }
                for g in data.get("activeGoals", [])
            ],
        },
    ),
    GarminConnectSensorEntityDescription(
        key="futureGoals",
        translation_key="future_goals",
        coordinator_type=CoordinatorType.GOALS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.get("futureGoals", [])),
        attributes_fn=lambda data: {
            "goals": [
                {
                    "name": g.get("name"),
                    "type": g.get("type"),
                    "target_distance": g.get("distanceInMeters"),
                    "target_duration": g.get("durationInSeconds"),
                    "start_date": g.get("startDate"),
                    "end_date": g.get("endDate"),
                    "activity_type": g.get("activityType"),
                }
                for g in data.get("futureGoals", [])
            ],
        },
    ),
    GarminConnectSensorEntityDescription(
        key="goalsHistory",
        translation_key="goals_history",
        coordinator_type=CoordinatorType.GOALS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.get("goalsHistory", [])),
        attributes_fn=lambda data: {
            "goals": [
                {
                    "name": g.get("name"),
                    "type": g.get("type"),
                    "progress_percent": (g.get("progress") or {}).get("percent"),
                    "start_date": g.get("startDate"),
                    "end_date": g.get("endDate"),
                }
                for g in data.get("goalsHistory", [])
            ],
        },
    ),
)


def _parse_iso(value: str) -> datetime.datetime | None:
    """Parse an ISO datetime string, returning None on failure."""
    try:
        return datetime.datetime.fromisoformat(value)
    except ValueError, TypeError:
        return None


def _count_recent_activities(data: dict[str, Any]) -> int:
    """Count activities started within the last 7 days.

    The library returns the 10 most recent activities regardless of age;
    the sensor state keeps its "activities this week" meaning.
    """
    cutoff = datetime.datetime.now(datetime.UTC) - timedelta(days=7)
    return len(
        [
            a
            for a in (data.get("lastActivities") or [])
            if isinstance(a.get("startTime"), datetime.datetime) and a["startTime"] >= cutoff
        ]
    )


# ── GEAR coordinator sensors ──────────────────────────────────────────────────
# Data from ha_garmin.fetch_gear_data() — dynamic gear sensors

GEAR_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="nextAlarm",
        translation_key="next_alarm",
        coordinator_type=CoordinatorType.GEAR,
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda data: next(
            (
                dt
                for a in (data.get("nextAlarm") or [])
                if isinstance(a, str)
                for dt in [_parse_iso(a)]
                if dt is not None
            ),
            None,
        ),
        attributes_fn=lambda data: {"next_alarms": data.get("nextAlarm")},
    ),
    GarminConnectSensorEntityDescription(
        key="solarIntensity",
        translation_key="solar_intensity",
        coordinator_type=CoordinatorType.GEAR,
        coordinator_context=SOLAR_CONTEXT,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: next(
            (
                d.get("solarUtilization")
                for d in (data.get("solarIntensity") or [])
                if d.get("solarUtilization") is not None
            ),
            None,
        ),
        attributes_fn=lambda data: {"devices": data.get("solarIntensity")},
    ),
    GarminConnectSensorEntityDescription(
        key="avgSolarUtilization",
        translation_key="avg_solar_intensity",
        coordinator_type=CoordinatorType.GEAR,
        coordinator_context=SOLAR_CONTEXT,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: next(
            (
                d.get("avgSolarUtilization")
                for d in (data.get("solarIntensity") or [])
                if d.get("avgSolarUtilization") is not None
            ),
            None,
        ),
        attributes_fn=lambda data: {"devices": data.get("solarIntensity")},
    ),
    GarminConnectSensorEntityDescription(
        key="totalActivityTimeGainMinutes",
        translation_key="solar_time_gained",
        coordinator_type=CoordinatorType.GEAR,
        coordinator_context=SOLAR_CONTEXT,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda data: next(
            (
                d.get("totalActivityTimeGainMinutes")
                for d in (data.get("solarIntensity") or [])
                if d.get("totalActivityTimeGainMinutes") is not None
            ),
            None,
        ),
        attributes_fn=lambda data: {"devices": data.get("solarIntensity")},
    ),
    GarminConnectSensorEntityDescription(
        key="devices",
        translation_key="devices",
        coordinator_type=CoordinatorType.GEAR,
        value_fn=lambda data: (
            len(data["devices"]) if isinstance(data.get("devices"), list) else None
        ),
        attributes_fn=lambda data: {
            "devices": data.get("devices"),
            "last_used_device": data.get("lastUsedDevice"),
        },
    ),
    GarminConnectSensorEntityDescription(
        key="sensors",
        translation_key="connected_sensors",
        coordinator_type=CoordinatorType.GEAR,
        value_fn=lambda data: (
            len(data["sensors"]) if isinstance(data.get("sensors"), list) else None
        ),
        attributes_fn=lambda data: {"sensors": data.get("sensors")},
    ),
)


# ── BLOOD PRESSURE coordinator sensors ────────────────────────────────────────
# Data from ha_garmin.fetch_blood_pressure_data()

BLOOD_PRESSURE_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="bpSystolic",
        translation_key="bp_systolic",
        coordinator_type=CoordinatorType.BLOOD_PRESSURE,
        native_unit_of_measurement="mmHg",
        state_class=SensorStateClass.MEASUREMENT,
        preserve_value=True,
        attributes_fn=lambda data: {
            k: v
            for k, v in {
                "diastolic": data.get("bpDiastolic"),
                "pulse": data.get("bpPulse"),
                "measurement_time": data.get("bpMeasurementTime"),
                "category": data.get("bpCategory"),
                "category_name": data.get("bpCategoryName"),
            }.items()
            if v is not None
        },
    ),
    GarminConnectSensorEntityDescription(
        key="bpDiastolic",
        translation_key="bp_diastolic",
        coordinator_type=CoordinatorType.BLOOD_PRESSURE,
        native_unit_of_measurement="mmHg",
        state_class=SensorStateClass.MEASUREMENT,
        preserve_value=True,
        attributes_fn=lambda data: {
            k: v
            for k, v in {
                "systolic": data.get("bpSystolic"),
                "pulse": data.get("bpPulse"),
                "measurement_time": data.get("bpMeasurementTime"),
                "category": data.get("bpCategory"),
                "category_name": data.get("bpCategoryName"),
            }.items()
            if v is not None
        },
    ),
    GarminConnectSensorEntityDescription(
        key="bpPulse",
        translation_key="bp_pulse",
        coordinator_type=CoordinatorType.BLOOD_PRESSURE,
        native_unit_of_measurement="bpm",
        state_class=SensorStateClass.MEASUREMENT,
        preserve_value=True,
        attributes_fn=lambda data: {
            k: v
            for k, v in {
                "systolic": data.get("bpSystolic"),
                "diastolic": data.get("bpDiastolic"),
                "measurement_time": data.get("bpMeasurementTime"),
                "category": data.get("bpCategory"),
                "category_name": data.get("bpCategoryName"),
            }.items()
            if v is not None
        },
    ),
    GarminConnectSensorEntityDescription(
        key="bpCategoryName",
        translation_key="bp_category",
        coordinator_type=CoordinatorType.BLOOD_PRESSURE,
        preserve_value=True,
        value_fn=lambda data: _humanize(data.get("bpCategoryName")),
        attributes_fn=lambda data: {
            k: v
            for k, v in {
                "systolic": data.get("bpSystolic"),
                "diastolic": data.get("bpDiastolic"),
                "category_code": data.get("bpCategory"),
                "measurement_time": data.get("bpMeasurementTime"),
            }.items()
            if v is not None
        },
    ),
)


# ── MENSTRUAL coordinator sensors ─────────────────────────────────────────────
# Data from ha_garmin.fetch_menstrual_data() — all disabled by default

_MENSTRUAL_PHASE_MAP = {
    1: "menstruation",
    2: "follicular",
    3: "ovulation",
    4: "luteal",
}


def _menstrual_day_summary(data: dict[str, Any]) -> dict[str, Any]:
    """Safely return menstrual daySummary dict."""
    return (data.get("menstrualData") or {}).get("daySummary") or {}


def _menstrual_day_log(data: dict[str, Any]) -> dict[str, Any]:
    """Safely return menstrual dayLog dict."""
    return (data.get("menstrualData") or {}).get("dayLog") or {}


def _menstrual_cycle_phase_attributes(data: dict[str, Any]) -> dict[str, Any]:
    """Extract extensive cycle phase summary attributes."""
    summary = _menstrual_day_summary(data)

    return {
        "cycle_start_date": summary.get("startDate"),
        "day_in_cycle": summary.get("dayInCycle"),
        "period_length": summary.get("periodLength"),
        "cycle_type": summary.get("cycleType"),
        "days_until_next_phase": summary.get("daysUntilNextPhase"),
        "length_of_current_phase": summary.get("lengthOfCurrentPhase"),
        "predicted_cycle_length": summary.get("predictedCycleLength"),
    }


def _menstrual_day_log_attributes(data: dict[str, Any]) -> dict[str, Any]:
    """Extract extensive daily log attributes."""
    day_log = _menstrual_day_log(data)

    attrs = {
        "calendar_date": day_log.get("calendarDate"),
        "symptoms": day_log.get("symptoms"),
        "moods": day_log.get("moods"),
        "discharge": day_log.get("discharge"),
        "flow": day_log.get("flow"),
        "notes": day_log.get("notes"),
        "sex_drive": day_log.get("sexDrive"),
        "sexual_activity": day_log.get("sexualActivity"),
        "has_baby_movement": day_log.get("hasBabyMovement"),
        "ovulation_day": day_log.get("ovulationDay"),
    }

    return {k: v for k, v in attrs.items() if v is not None}


def _menstrual_calendar_summaries(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Safely return menstrual calendar cycleSummaries list."""
    return (data.get("menstrualCalendar") or {}).get("cycleSummaries") or []


def _menstrual_cycle_start(data: dict[str, Any]) -> dt_date | None:
    """Return current cycle startDate."""
    s = _menstrual_day_summary(data)
    start = s.get("startDate")
    if not start:
        return None
    try:
        return datetime.datetime.strptime(start, "%Y-%m-%d").date()
    except ValueError:
        return None


def _menstrual_next_predicted_cycle_start(data: dict[str, Any]) -> dt_date | None:
    """Return the closest next predicted cycle startDate from calendar."""
    today = dt_util.now().date()

    def valid_future_dates() -> Iterator[dt_date]:
        for cycle in _menstrual_calendar_summaries(data):
            if cycle.get("predictedCycle") is True and isinstance(cycle.get("startDate"), str):
                try:
                    d = datetime.datetime.strptime(cycle["startDate"], "%Y-%m-%d").date()
                    if d >= today:
                        yield d
                except ValueError:
                    pass

    return min(valid_future_dates(), default=None)


def _menstrual_fertile_window_start(data: dict[str, Any]) -> dt_date | None:
    """Compute fertile window start date from cycle start + offset."""
    start_date = _menstrual_cycle_start(data)
    if not start_date:
        return None
    s = _menstrual_day_summary(data)
    fw_start = s.get("fertileWindowStart")
    if not isinstance(fw_start, int) or fw_start <= 0:
        return None
    return start_date + timedelta(days=fw_start - 1)


def _menstrual_fertile_window_end(data: dict[str, Any]) -> dt_date | None:
    """Compute fertile window end date from start + length."""
    start_date = _menstrual_cycle_start(data)
    if not start_date:
        return None
    s = _menstrual_day_summary(data)
    fw_start = s.get("fertileWindowStart")
    fw_len = s.get("lengthOfFertileWindow")
    if not isinstance(fw_start, int) or fw_start <= 0 or not isinstance(fw_len, int) or fw_len <= 0:
        return None
    fertile_start = start_date + timedelta(days=fw_start - 1)
    return fertile_start + timedelta(days=fw_len - 1)


MENSTRUAL_CYCLE_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="menstrualCyclePhase",
        translation_key="menstrual_cycle_phase",
        coordinator_type=CoordinatorType.MENSTRUAL,
        entity_registry_enabled_default=False,
        device_class=SensorDeviceClass.ENUM,
        options=list(MENSTRUAL_PHASE_OPTIONS),
        value_fn=lambda data: (
            _MENSTRUAL_PHASE_MAP.get(int(_menstrual_day_summary(data)["currentPhase"]))
            if isinstance(_menstrual_day_summary(data).get("currentPhase"), int)
            else None
        ),
        attributes_fn=_menstrual_cycle_phase_attributes,
    ),
    GarminConnectSensorEntityDescription(
        key="menstrualCycleDay",
        translation_key="menstrual_cycle_day",
        coordinator_type=CoordinatorType.MENSTRUAL,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value_fn=lambda data: _menstrual_day_summary(data).get("dayInCycle"),
        attributes_fn=_menstrual_day_log_attributes,
    ),
    GarminConnectSensorEntityDescription(
        key="menstrualDaysUntilNextPhase",
        translation_key="menstrual_days_until_next_phase",
        coordinator_type=CoordinatorType.MENSTRUAL,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value_fn=lambda data: _menstrual_day_summary(data).get("daysUntilNextPhase"),
        attributes_fn=lambda _: {},
    ),
    GarminConnectSensorEntityDescription(
        key="menstrualCycleStart",
        translation_key="menstrual_cycle_start",
        coordinator_type=CoordinatorType.MENSTRUAL,
        device_class=SensorDeviceClass.DATE,
        entity_registry_enabled_default=False,
        value_fn=_menstrual_cycle_start,
        attributes_fn=lambda _: {},
    ),
    GarminConnectSensorEntityDescription(
        key="menstrualNextPredictedCycleStart",
        translation_key="menstrual_next_predicted_cycle_start",
        coordinator_type=CoordinatorType.MENSTRUAL,
        device_class=SensorDeviceClass.DATE,
        entity_registry_enabled_default=False,
        value_fn=_menstrual_next_predicted_cycle_start,
        attributes_fn=lambda _: {},
    ),
    GarminConnectSensorEntityDescription(
        key="menstrualFertileWindowStart",
        translation_key="menstrual_fertile_window_start",
        coordinator_type=CoordinatorType.MENSTRUAL,
        device_class=SensorDeviceClass.DATE,
        entity_registry_enabled_default=False,
        value_fn=_menstrual_fertile_window_start,
        attributes_fn=lambda _: {},
    ),
    GarminConnectSensorEntityDescription(
        key="menstrualFertileWindowEnd",
        translation_key="menstrual_fertile_window_end",
        coordinator_type=CoordinatorType.MENSTRUAL,
        device_class=SensorDeviceClass.DATE,
        entity_registry_enabled_default=False,
        value_fn=_menstrual_fertile_window_end,
        attributes_fn=lambda _: {},
    ),
    GarminConnectSensorEntityDescription(
        key="menstrualPeriodLength",
        translation_key="menstrual_period_length",
        coordinator_type=CoordinatorType.MENSTRUAL,
        native_unit_of_measurement=UnitOfTime.DAYS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value_fn=lambda data: _menstrual_day_summary(data).get("periodLength"),
        attributes_fn=lambda _: {},
    ),
    GarminConnectSensorEntityDescription(
        key="menstrualCycleType",
        translation_key="menstrual_cycle_type",
        coordinator_type=CoordinatorType.MENSTRUAL,
        entity_registry_enabled_default=False,
        value_fn=lambda data: _menstrual_day_summary(data).get("cycleType"),
        attributes_fn=lambda _: {},
    ),
)


# ── NUTRITION coordinator sensors ────────────────────────────────────────────
# Keys match ha_garmin.fetch_nutrition_data() output. Requires Connect+ with
# nutrition logging set up; disabled by default like menstrual sensors.

NUTRITION_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="nutritionConsumedCalories",
        translation_key="nutrition_consumed_calories",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.TOTAL,
        daily_total=True,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
        attributes_fn=lambda data: (
            {"meals": data["nutritionMeals"]} if data.get("nutritionMeals") else {}
        ),
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionConsumedProtein",
        translation_key="nutrition_consumed_protein",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.TOTAL,
        daily_total=True,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        suggested_display_precision=1,
        entity_registry_enabled_default=False,
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionConsumedFat",
        translation_key="nutrition_consumed_fat",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.TOTAL,
        daily_total=True,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        suggested_display_precision=1,
        entity_registry_enabled_default=False,
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionConsumedCarbs",
        translation_key="nutrition_consumed_carbs",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.TOTAL,
        daily_total=True,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        suggested_display_precision=1,
        entity_registry_enabled_default=False,
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionCalorieGoal",
        translation_key="nutrition_calorie_goal",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionProteinGoal",
        translation_key="nutrition_protein_goal",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionFatGoal",
        translation_key="nutrition_fat_goal",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionCarbsGoal",
        translation_key="nutrition_carbs_goal",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionRemainingCalories",
        translation_key="nutrition_remaining_calories",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_CALORIE,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionLoggedEntries",
        translation_key="nutrition_logged_entries",
        coordinator_type=CoordinatorType.NUTRITION,
        state_class=SensorStateClass.TOTAL,
        daily_total=True,
        native_unit_of_measurement="entries",
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
    ),
    GarminConnectSensorEntityDescription(
        key="nutritionLastLoggedTime",
        translation_key="nutrition_last_logged",
        coordinator_type=CoordinatorType.NUTRITION,
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)


# ── MOVE IQ coordinator sensors ───────────────────────────────────────────────
# Data from ha_garmin.fetch_move_iq_data(): walks, runs and rides the watch
# detects on its own. They are not saved activities, so the activity sensors
# never see them. Disabled by default: the coordinator is only polled while
# one is enabled. Daily totals keep long-term statistics, so weekly, monthly
# and yearly figures come from the statistics cards.


def _move_iq_type_minutes(data: dict[str, Any], activity_type: str) -> int:
    """Minutes of one Move IQ activity type today (0 when none was detected)."""
    by_type = (data.get("moveIqToday") or {}).get("byType") or {}
    return int((by_type.get(activity_type) or {}).get("minutes", 0))


def _move_iq_type_sensor(activity_type: str) -> GarminConnectSensorEntityDescription:
    return GarminConnectSensorEntityDescription(
        key=f"moveIq{activity_type.capitalize()}MinutesToday",
        translation_key=f"move_iq_{activity_type}_minutes_today",
        coordinator_type=CoordinatorType.MOVE_IQ,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL,
        daily_total=True,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
        value_fn=lambda data: _move_iq_type_minutes(data, activity_type),
        attributes_fn=lambda data: {
            "events": ((data.get("moveIqToday") or {}).get("byType") or {})
            .get(activity_type, {})
            .get("count", 0)
        },
    )


MOVE_IQ_SENSORS: tuple[GarminConnectSensorEntityDescription, ...] = (
    GarminConnectSensorEntityDescription(
        key="moveIqMinutesToday",
        translation_key="move_iq_minutes_today",
        coordinator_type=CoordinatorType.MOVE_IQ,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL,
        daily_total=True,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
        value_fn=lambda data: (data.get("moveIqToday") or {}).get("minutes"),
        attributes_fn=lambda data: {
            "by_type": (data.get("moveIqToday") or {}).get("byType") or {},
            "last_7_days": data.get("moveIqLast7Days") or {},
        },
    ),
    GarminConnectSensorEntityDescription(
        key="moveIqEventsToday",
        translation_key="move_iq_events_today",
        coordinator_type=CoordinatorType.MOVE_IQ,
        state_class=SensorStateClass.TOTAL,
        daily_total=True,
        native_unit_of_measurement="events",
        entity_registry_enabled_default=False,
        value_fn=lambda data: (data.get("moveIqToday") or {}).get("count"),
    ),
    _move_iq_type_sensor("walking"),
    _move_iq_type_sensor("running"),
    _move_iq_type_sensor("cycling"),
    GarminConnectSensorEntityDescription(
        key="lastMoveIqEvent",
        translation_key="last_move_iq_event",
        coordinator_type=CoordinatorType.MOVE_IQ,
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_registry_enabled_default=False,
        value_fn=lambda data: (data.get("lastMoveIqEvent") or {}).get("startTime"),
        attributes_fn=lambda data: {
            **(
                {
                    "activity_type": last.get("activityType"),
                    "activity_sub_type": last.get("activitySubType"),
                    "end_time": last.get("endTime"),
                    "duration_minutes": last.get("durationMinutes"),
                }
                if (last := data.get("lastMoveIqEvent"))
                else {}
            ),
            "recent_events": data.get("moveIqEvents") or [],
        },
    ),
)


# ── Map coordinator type → (descriptions, coordinator instance attr) ──────────

_COORDINATOR_SENSOR_MAP: tuple[
    tuple[CoordinatorType, tuple[GarminConnectSensorEntityDescription, ...]], ...
] = (
    (CoordinatorType.CORE, CORE_SENSOR_DESCRIPTIONS),
    (CoordinatorType.ACTIVITY, ACTIVITY_TRACKING_SENSORS),
    (CoordinatorType.TRAINING, TRAINING_SENSORS),
    (CoordinatorType.BODY, (*BODY_COMPOSITION_SENSORS, *HYDRATION_SENSORS, *FITNESS_AGE_SENSORS)),
    (CoordinatorType.GOALS, GOALS_SENSORS),
    (CoordinatorType.GEAR, GEAR_SENSORS),
    (CoordinatorType.BLOOD_PRESSURE, BLOOD_PRESSURE_SENSORS),
    (CoordinatorType.MENSTRUAL, MENSTRUAL_CYCLE_SENSORS),
    (CoordinatorType.NUTRITION, NUTRITION_SENSORS),
    (CoordinatorType.MOVE_IQ, MOVE_IQ_SENSORS),
)

_COORDINATOR_ATTR: dict[CoordinatorType, str] = {
    CoordinatorType.CORE: "core",
    CoordinatorType.ACTIVITY: "activity",
    CoordinatorType.TRAINING: "training",
    CoordinatorType.BODY: "body",
    CoordinatorType.GOALS: "goals",
    CoordinatorType.GEAR: "gear",
    CoordinatorType.BLOOD_PRESSURE: "blood_pressure",
    CoordinatorType.MENSTRUAL: "menstrual",
    CoordinatorType.NUTRITION: "nutrition",
    CoordinatorType.MOVE_IQ: "move_iq",
}


def _async_migrate_sleep_duration_entity_id(registry: er.EntityRegistry) -> None:
    """Rename the legacy duplicate 'Sleep duration' entity_id if it exists."""
    old_entity_id = "sensor.garmin_connect_sleep_duration_2"
    if registry.async_get(old_entity_id) is None:
        return
    try:
        registry.async_update_entity(
            old_entity_id,
            new_entity_id="sensor.garmin_connect_sleep_duration",
        )
    except ValueError, KeyError:
        pass


def _async_migrate_gear_unique_ids(
    registry: er.EntityRegistry, entry_id: str, gear_data: dict[str, Any]
) -> None:
    """Migrate gear sensor unique_ids from name-slug format to UUID format.

    Only runs when old name-slug unique_ids still exist in the registry.
    """
    for gear_stat in gear_data.get("gearStats") or []:
        gear_name = gear_stat.get("gearName") or gear_stat.get("customMakeModel") or "Unknown"
        gear_uuid = gear_stat.get("uuid") or gear_stat.get("gearUuid", "")
        if not gear_uuid:
            continue
        old_unique_id = f"{entry_id}_gear_{gear_name.lower().replace(' ', '_').replace('-', '_')}"
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, old_unique_id)
        if entity_id is None:
            continue
        new_unique_id = f"{entry_id}_gear_{gear_uuid}"
        try:
            registry.async_update_entity(entity_id, new_unique_id=new_unique_id)
        except ValueError:
            # A UUID-based entity already exists (e.g. an earlier partial
            # migration); the stale slug entity must not block platform setup.
            registry.async_remove(entity_id)


@callback
def _registered_ptw_sports(ent_reg: er.EntityRegistry, entry_id: str) -> set[str]:
    """Sports (lower case) of the entry's power-to-weight and FTP sensors in the registry."""
    sports: set[str] = set()
    for reg_entry in er.async_entries_for_config_entry(ent_reg, entry_id):
        if reg_entry.domain != "sensor":
            continue
        for sensor_type in ("ptw", "ftp"):
            prefix = f"{entry_id}_{sensor_type}_"
            if reg_entry.unique_id.startswith(prefix):
                sports.add(reg_entry.unique_id.removeprefix(prefix))
    return sports


@callback
def _registered_gear_uuids(ent_reg: er.EntityRegistry, entry_id: str) -> set[str]:
    """Gear uuids of the entry's gear sensors in the entity registry."""
    prefix = f"{entry_id}_gear_"
    return {
        reg_entry.unique_id.removeprefix(prefix)
        for reg_entry in er.async_entries_for_config_entry(ent_reg, entry_id)
        if reg_entry.domain == "sensor" and reg_entry.unique_id.startswith(prefix)
    }


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GarminConnectConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Garmin Connect sensors."""
    coordinators = entry.runtime_data

    entities: list[
        GarminConnectSensor | GarminConnectGearSensor | GarminConnectPowerToWeightSensor
    ] = []

    for coord_type, descriptions in _COORDINATOR_SENSOR_MAP:
        coordinator = getattr(coordinators, _COORDINATOR_ATTR[coord_type])
        for description in descriptions:
            entities.append(GarminConnectSensor(coordinator, description, entry.entry_id))

    ent_reg = er.async_get(hass)

    # One-time migration: rename the duplicate "Sleep duration" entity_id.
    _async_migrate_sleep_duration_entity_id(ent_reg)

    # One-time migration: update gear sensor unique_ids from the old name-slug
    # format to the UUID-based format.
    gear_migrated = False

    # Dynamic gear sensors: one per gear item, added as gear appears and
    # removed from the registry once Garmin no longer lists it.
    known_gear_uuids: set[str] = set()
    gear_pruned_registry = False

    @callback
    def _async_sync_gear() -> list[GarminConnectGearSensor]:
        """Return sensors for gear not seen before; drop entities for gear that is gone."""
        nonlocal gear_migrated, gear_pruned_registry
        gear_stats = (coordinators.gear.data or {}).get("gearStats") or []
        if not gear_migrated and gear_stats:
            _async_migrate_gear_unique_ids(ent_reg, entry.entry_id, coordinators.gear.data)
            gear_migrated = True
        current: dict[str, str] = {}
        for gear_stat in gear_stats:
            gear_uuid = gear_stat.get("uuid") or gear_stat.get("gearUuid", "")
            if gear_uuid:
                current[gear_uuid] = (
                    gear_stat.get("gearName") or gear_stat.get("customMakeModel") or "Unknown"
                )

        new_entities = [
            GarminConnectGearSensor(
                coordinators.gear,
                gear_uuid=gear_uuid,
                gear_name=gear_name,
                entry_id=entry.entry_id,
            )
            for gear_uuid, gear_name in current.items()
            if gear_uuid not in known_gear_uuids
        ]

        # Only prune against a non-empty list: an empty one is far more likely a
        # failed gear call than the user having deleted every item at once.
        if current:
            stale = known_gear_uuids - current.keys()
            if not gear_pruned_registry:
                # Gear deleted in Garmin while HA was stopped never shows up in
                # known_gear_uuids; catch it once from the registry.
                stale |= _registered_gear_uuids(ent_reg, entry.entry_id) - current.keys()
                gear_pruned_registry = True
            for gear_uuid in stale:
                entity_id = ent_reg.async_get_entity_id(
                    "sensor", DOMAIN, f"{entry.entry_id}_gear_{gear_uuid}"
                )
                if entity_id:
                    ent_reg.async_remove(entity_id)
            known_gear_uuids.intersection_update(current)

        known_gear_uuids.update(current)
        return new_entities

    entities.extend(_async_sync_gear())

    # Dynamic power-to-weight sensors (one PTW + one FTP sensor per sport)
    # Lower-cased, like the unique ids: a sport Garmin re-cases is the same sport.
    known_ptw_sports: set[str] = set()
    ptw_pruned_registry = False

    @callback
    def _async_new_ptw() -> list[GarminConnectPowerToWeightSensor]:
        """Return PTW/FTP sensors for sports not seen before; drop sports that are gone."""
        nonlocal ptw_pruned_registry
        ptw_list = (coordinators.training.data or {}).get("powerToWeight") or []
        current = {
            ptw_entry["sport"].lower(): ptw_entry["sport"]
            for ptw_entry in ptw_list
            if isinstance(ptw_entry.get("sport"), str) and ptw_entry["sport"]
        }
        # As with gear: only prune against a non-empty list, and sweep the
        # registry once for sports that vanished while HA was stopped.
        if current:
            stale = known_ptw_sports - current.keys()
            if not ptw_pruned_registry:
                stale |= _registered_ptw_sports(ent_reg, entry.entry_id) - current.keys()
                ptw_pruned_registry = True
            for sport in stale:
                for sensor_type in ("ptw", "ftp"):
                    entity_id = ent_reg.async_get_entity_id(
                        "sensor", DOMAIN, f"{entry.entry_id}_{sensor_type}_{sport}"
                    )
                    if entity_id:
                        ent_reg.async_remove(entity_id)
            known_ptw_sports.intersection_update(current)
        new_entities: list[GarminConnectPowerToWeightSensor] = []
        for key, sport in current.items():
            if key in known_ptw_sports:
                continue
            known_ptw_sports.add(key)
            new_entities.extend(
                GarminConnectPowerToWeightSensor(
                    coordinators.training,
                    sport=sport,
                    sensor_type=sensor_type,
                    entry_id=entry.entry_id,
                )
                for sensor_type in ("ptw", "ftp")
            )
        return new_entities

    entities.extend(_async_new_ptw())

    @callback
    def _async_gear_updated() -> None:
        if new_entities := _async_sync_gear():
            async_add_entities(new_entities)

    @callback
    def _async_training_updated() -> None:
        if new_entities := _async_new_ptw():
            async_add_entities(new_entities)

    entry.async_on_unload(coordinators.gear.async_add_listener(_async_gear_updated))
    entry.async_on_unload(coordinators.training.async_add_listener(_async_training_updated))

    async_add_entities(entities)


class GarminConnectSensor(CoordinatorEntity[BaseGarminCoordinator], RestoreSensor):
    """Representation of a Garmin Connect sensor.

    Sensors with ``preserve_value`` restore their last state on startup so a
    value Garmin only reports once a day (weight, sleep, HRV) does not go
    unknown after every restart.
    """

    entity_description: GarminConnectSensorEntityDescription
    _attr_has_entity_name = True
    # The lastActivityRoute polyline is a full GPS track and blows past the recorder's
    # hard 16 KiB attribute cap, which makes it drop the entity's attributes wholesale.
    # The Body Battery samples can too, late in the day. The overnight stress samples are
    # smaller but would be copied into every recorded row, and so would a week of Move IQ
    # events. The workout lists (last 10 workouts, two months of scheduled ones) and a
    # workout's full step tree can pass the cap the same way. Keep them live-only for
    # cards and templates; the rest still records.
    _unrecorded_attributes = frozenset(
        {
            "polyline",
            "sleep_stress",
            "timeline",
            "last_workouts",
            "upcoming",
            "workoutSteps",
            "recent_events",
        }
    )

    def __init__(
        self,
        coordinator: BaseGarminCoordinator,
        description: GarminConnectSensorEntityDescription,
        entry_id: str,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, context=description.coordinator_context)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Garmin Connect",
            manufacturer="Garmin",
            entry_type=DeviceEntryType.SERVICE,
        )
        self._last_known_value: str | int | float | datetime.datetime | None = None
        self._last_known_attributes: dict[str, Any] = {}

    async def async_added_to_hass(self) -> None:
        """Restore the last known value for sensors that preserve it."""
        await super().async_added_to_hass()
        if not self.entity_description.preserve_value:
            return
        last = await self.async_get_last_sensor_data()
        if last is None or last.native_value is None:
            return
        value = cast(str | int | float | datetime.datetime | None, last.native_value)
        options = self.entity_description.options
        if options is not None:
            # A state saved before this sensor became an ENUM (e.g. "Balanced")
            # must not be shown: HA rejects states outside the options.
            value = _enum_slug(value)
            if value not in options:
                return
        self._last_known_value = value

    @property
    def available(self) -> bool:
        """Unavailable until the first fetch, unless a restored value can be shown."""
        if not super().available:
            return False
        if self.coordinator.data is not None:
            available_fn = self.entity_description.available_fn
            return available_fn is None or available_fn(self.coordinator.data)
        return self.entity_description.preserve_value and self._last_known_value is not None

    @property
    def native_value(self) -> str | int | float | datetime.datetime | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return self._last_known_value if self.entity_description.preserve_value else None

        if self.entity_description.value_fn is not None:
            raw = self.entity_description.value_fn(self.coordinator.data)
        else:
            raw = self.coordinator.data.get(self.entity_description.key)

        # Explicitly narrow the type for mypy
        value = cast(str | int | float | datetime.datetime | None, raw)

        if value is None:
            return self._last_known_value if self.entity_description.preserve_value else None

        if self.entity_description.preserve_value:
            self._last_known_value = value

        return value

    @property
    def last_reset(self) -> datetime.datetime | None:
        """Return the start of the day represented by the total."""
        if not self.entity_description.daily_total:
            return None
        if self.entity_description.coordinator_type is CoordinatorType.MOVE_IQ:
            data = self.coordinator.data
            return cast(datetime.datetime, data["moveIqDayStart"]) if data else None
        return dt_util.start_of_local_day()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes.

        A sensor that keeps its last value while Garmin has no data keeps the
        matching attributes too, e.g. weight keeps its measurement time.
        """
        if self.entity_description.attributes_fn is None:
            return {}
        if not self.coordinator.data:
            return self._last_known_attributes if self.entity_description.preserve_value else {}
        attributes = self.entity_description.attributes_fn(self.coordinator.data)
        if self.entity_description.preserve_value and attributes:
            self._last_known_attributes = attributes
        return attributes


class GarminConnectGearSensor(CoordinatorEntity[GearCoordinator], SensorEntity):
    """Representation of a dynamic Garmin Connect gear sensor."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: GearCoordinator,
        gear_uuid: str,
        gear_name: str,
        entry_id: str,
    ) -> None:
        """Initialize the gear sensor."""
        super().__init__(coordinator)
        self._gear_uuid = gear_uuid
        self._gear_name = gear_name or "Unknown"
        self._attr_native_unit_of_measurement = UnitOfLength.METERS
        self._attr_device_class = SensorDeviceClass.DISTANCE
        self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        self._attr_suggested_display_precision = 0
        self._attr_unique_id = f"{entry_id}_gear_{gear_uuid}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Garmin Connect",
            manufacturer="Garmin",
            entry_type=DeviceEntryType.SERVICE,
        )

    def _gear_stat(self) -> dict[str, Any] | None:
        """This gear's entry in the coordinator data, if present."""
        for gear_stat in (self.coordinator.data or {}).get("gearStats") or []:
            if (gear_stat.get("uuid") or gear_stat.get("gearUuid")) == self._gear_uuid:
                return cast(dict[str, Any], gear_stat)
        return None

    @property
    def name(self) -> str:
        """Return the gear's current name; a rename in Garmin shows on the next poll."""
        if (gear_stat := self._gear_stat()) is not None:
            self._gear_name = (
                gear_stat.get("gearName") or gear_stat.get("customMakeModel") or self._gear_name
            )
        return self._gear_name

    @property
    def native_value(self) -> float | int | None:
        """Return total distance for this gear in meters."""
        if (gear_stat := self._gear_stat()) is None:
            return None
        return cast(float | int | None, gear_stat.get("totalDistance"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return gear details as attributes."""
        if (gear_stat := self._gear_stat()) is not None:
            return {
                "gear_uuid": self._gear_uuid,
                "total_activities": gear_stat.get("totalActivities"),
                "date_begin": gear_stat.get("dateBegin"),
                "date_end": gear_stat.get("dateEnd"),
                "gear_make_name": gear_stat.get("gearMakeName"),
                "gear_model_name": gear_stat.get("gearModelName"),
                "gear_status_name": gear_stat.get("gearStatusName"),
                "custom_make_model": gear_stat.get("customMakeModel"),
                "maximum_meters": gear_stat.get("maximumMeters"),
                "maximum_seconds": gear_stat.get("maximumSeconds"),
                "total_duration_seconds": gear_stat.get("totalDurationSeconds"),
                "days_used": gear_stat.get("daysUsed"),
                "notes": gear_stat.get("notes"),
                "default_for_activity": gear_stat.get("defaultForActivity", []),
            }
        return {}


class GarminConnectPowerToWeightSensor(CoordinatorEntity[TrainingCoordinator], SensorEntity):
    """Representation of a dynamic Garmin Connect power-to-weight or FTP sensor."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: TrainingCoordinator,
        sport: str,
        sensor_type: str,
        entry_id: str,
    ) -> None:
        """Initialize the power-to-weight sensor.

        sensor_type must be 'ptw' (power-to-weight in W/kg) or 'ftp' (watts).
        """
        super().__init__(coordinator)
        self._sport = sport
        self._sensor_type = sensor_type
        sport_display = sport.replace("_", " ").title()
        self._attr_translation_placeholders = {"sport": sport_display}
        if sensor_type == "ptw":
            self._attr_translation_key = "power_to_weight"
            self._attr_native_unit_of_measurement = "W/kg"
            self._attr_suggested_display_precision = 2
        else:
            self._attr_translation_key = "functional_threshold_power"
            self._attr_native_unit_of_measurement = UnitOfPower.WATT
            self._attr_device_class = SensorDeviceClass.POWER
        self._attr_unique_id = f"{entry_id}_{sensor_type}_{sport.lower()}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Garmin Connect",
            manufacturer="Garmin",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def suggested_object_id(self) -> str | None:
        """Object id including the sport.

        HA's default suggested_object_id doesn't resolve
        translation_placeholders (issue #585) -- it uses a separate,
        placeholder-unaware translation lookup from the one that renders
        the display name, so every sport collapses to the same bare
        "power to weight"/"ftp" string and HA numbers them _2, _3, ...
        Only affects newly-registered entities; existing ones keep
        whatever id they already have.
        """
        sport_display = self._sport.replace("_", " ").title()
        prefix = "Power to Weight" if self._sensor_type == "ptw" else "FTP"
        return f"{prefix} {sport_display}"

    def _get_entry(self) -> dict[str, Any] | None:
        """Return the powerToWeight entry for this sport, or None."""
        ptw_list: list[dict[str, Any]] = (self.coordinator.data or {}).get("powerToWeight") or []
        sport = self._sport.lower()
        for entry in ptw_list:
            if str(entry.get("sport") or "").lower() == sport:
                return entry
        return None

    @property
    def native_value(self) -> float | int | None:
        """Return the sensor value."""
        entry = self._get_entry()
        if entry is None:
            return None
        key = "powerToWeight" if self._sensor_type == "ptw" else "functionalThresholdPower"
        return cast(float | int | None, entry.get(key))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional state attributes."""
        entry = self._get_entry()
        if entry is None:
            return {}
        attrs: dict[str, Any] = {
            "sport": self._sport,
            "weight_kg": entry.get("weight"),
            "calendar_date": entry.get("calendarDate"),
            "ftp_created": entry.get("ftpCreateTime"),
            "weight_created": entry.get("weightCreateTime"),
            "is_stale": entry.get("isStale"),
        }
        if self._sensor_type == "ptw":
            attrs["ftp"] = entry.get("functionalThresholdPower")
        else:
            attrs["power_to_weight"] = entry.get("powerToWeight")
        return attrs
