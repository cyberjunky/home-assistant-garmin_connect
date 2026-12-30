"""Fixtures for Garmin Connect tests."""

from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from ha_garmin import GarminAuth, GarminClient
from pytest_homeassistant.common import MockConfigEntry

from custom_components.garmin_connect.const import (
    CONF_CLIENT_ID,
    CONF_REFRESH_TOKEN,
    CONF_TOKEN,
    DOMAIN,
)

ENTRY_DATA = {
    CONF_TOKEN: "mock_token.eyJleHAiOjk5OTk5OTk5OTl9.sig",
    CONF_REFRESH_TOKEN: "mock_refresh_token",
    CONF_CLIENT_ID: "GARMIN_CONNECT_MOBILE_ANDROID_DI",
}


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a mocked config entry that mirrors the real ConfigEntry API."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="test@example.com",
        data=dict(ENTRY_DATA),
        options={},
        unique_id="123456789",
        entry_id="test_entry_id",
        version=2,
    )


@pytest.fixture
def mock_auth() -> Generator[MagicMock]:
    """Return a mock GarminAuth patched into the integration module.

    ``spec=`` instead of ``autospec=True``: same attribute checking (async
    methods become AsyncMock), without autospeccing the whole class per test.
    """
    with patch("custom_components.garmin_connect.GarminAuth") as mock_cls:
        auth = mock_cls.return_value = MagicMock(spec=GarminAuth)
        auth.di_token = ENTRY_DATA[CONF_TOKEN]
        auth.di_refresh_token = ENTRY_DATA[CONF_REFRESH_TOKEN]
        auth.di_client_id = ENTRY_DATA[CONF_CLIENT_ID]
        yield auth


@pytest.fixture
def mock_client() -> Generator[MagicMock]:
    """Return a mock GarminClient with all fetch methods stubbed."""
    with patch("custom_components.garmin_connect.GarminClient") as mock_cls:
        client = mock_cls.return_value = MagicMock(spec=GarminClient)
        client.now.return_value = datetime(2026, 7, 5, 23, 55, tzinfo=UTC)
        client.fetch_core_data = AsyncMock(return_value=mock_core_data())
        client.fetch_activity_data = AsyncMock(return_value=mock_activity_data())
        client.fetch_training_data = AsyncMock(return_value=mock_training_data())
        client.fetch_body_data = AsyncMock(return_value=mock_body_data())
        client.fetch_goals_data = AsyncMock(return_value=mock_goals_data())
        client.fetch_gear_data = AsyncMock(return_value=mock_gear_data())
        client.fetch_blood_pressure_data = AsyncMock(return_value=mock_blood_pressure_data())
        client.fetch_menstrual_data = AsyncMock(return_value=mock_menstrual_data())
        client.fetch_nutrition_data = AsyncMock(return_value=mock_nutrition_data())
        client.fetch_move_iq_data = AsyncMock(return_value=mock_move_iq_data())
        yield client


# ── Per-coordinator sample data ──────────────────────────────────────────────


def mock_core_data() -> dict:
    """Sample data for CoreCoordinator (fetch_core_data output)."""
    return {
        "totalSteps": 10000,
        "dailyStepGoal": 10000,
        "yesterdaySteps": 9500,
        "weeklyStepAvg": 8500,
        "totalDistanceMeters": 8000.0,
        "yesterdayDistance": 7500.0,
        "weeklyDistanceAvg": 7200.0,
        "floorsAscended": 10,
        "floorsDescended": 5,
        "userFloorsAscendedGoal": 10,
        "floorsAscendedInMeters": 30.0,
        "floorsDescendedInMeters": 15.0,
        "totalKilocalories": 2200,
        "activeKilocalories": 500,
        "bmrKilocalories": 1700,
        "burnedKilocalories": 1800,
        "consumedKilocalories": 2500,
        "remainingKilocalories": 700,
        "restingHeartRate": 60,
        "maxHeartRate": 150,
        "minHeartRate": 50,
        "lastSevenDaysAvgRestingHeartRate": 62,
        "minAvgHeartRate": 55,
        "maxAvgHeartRate": 145,
        "abnormalHeartRateAlertsCount": 0,
        "averageStressLevel": 30,
        "maxStressLevel": 75,
        "stressQualifierText": "calm",
        "stressMinutes": 360,
        "restStressMinutes": 180,
        "activityStressMinutes": 45,
        "lowStressMinutes": 90,
        "mediumStressMinutes": 30,
        "highStressMinutes": 15,
        "uncategorizedStressMinutes": 0,
        "stressPercentage": 50.0,
        "restStressPercentage": 25.0,
        "activityStressPercentage": 6.25,
        "uncategorizedStressPercentage": 0.0,
        "lowStressPercentage": 12.5,
        "mediumStressPercentage": 4.17,
        "highStressPercentage": 2.08,
        "sleepingMinutes": 480,
        "sleepTimeMinutes": 450,
        "measurableAsleepDurationMinutes": 430,
        "measurableAwakeDurationMinutes": 20,
        "sleepScore": 82,
        "avgSleepStress": 21.0,
        "awakeCount": 2,
        "restlessMomentsCount": 50,
        "avgSleepHeartRate": 58.0,
        "sleepBodyBatteryChange": 48,
        "sleepScores": {
            "overall": {"value": 82, "qualifierKey": "GOOD"},
            "stress": {"qualifierKey": "FAIR", "optimalStart": 0.0, "optimalEnd": 15.0},
            "remPercentage": {"value": 20, "qualifierKey": "FAIR"},
        },
        "sleepScoreFeedback": "POSITIVE_LONG_AND_DEEP",
        "sleepScoreInsight": "NONE",
        "sleepScorePersonalizedInsight": "RHYTHM_POS_GOOD_SLEEP",
        "deepSleepMinutes": 120,
        "lightSleepMinutes": 240,
        "remSleepMinutes": 120,
        "awakeSleepMinutes": 20,
        "napTimeMinutes": 0,
        "unmeasurableSleepMinutes": 0,
        "bodyBatteryMostRecentValue": 80,
        "bodyBatteryHighestValue": 95,
        "bodyBatteryLowestValue": 20,
        "bodyBatteryChargedValue": 40,
        "bodyBatteryDrainedValue": 20,
        "activeMinutes": 45,
        "highlyActiveMinutes": 20,
        "sedentaryMinutes": 500,
        "moderateIntensityMinutes": 25,
        "vigorousIntensityMinutes": 10,
        "intensityMinutesGoal": 150,
        "totalIntensityMinutes": 35,
        "averageSpo2": 97.0,
        "lowestSpo2": 93,
        "latestSpo2": 98,
        "latestSpo2ReadingTime": datetime(2026, 1, 24, 5, 30, 0, tzinfo=UTC),
        "highestRespirationValue": 18.0,
        "lowestRespirationValue": 12.0,
        "latestRespirationValue": 15.0,
        "latestRespirationTime": datetime(2026, 1, 24, 11, 0, 0, tzinfo=UTC),
        "avgSleepRespirationValue": 14.2,
        "averageMonitoringEnvironmentAltitude": 50.0,
        "wellnessStartTime": datetime(2026, 1, 23, 23, 0, 0, tzinfo=UTC),
        "wellnessEndTime": datetime(2026, 1, 24, 16, 0, 0, tzinfo=UTC),
        "wellnessDistanceMeters": 8000.0,
        "wellnessActiveKilocalories": 500,
        "wellnessKilocalories": 2200,
        "lastSyncTimestamp": datetime(2026, 1, 24, 12, 0, 0, tzinfo=UTC),
    }


def mock_activity_data() -> dict:
    """Sample data for ActivityCoordinator (fetch_activity_data output)."""
    return {
        "lastActivity": {
            "activityId": 12345,
            "activityName": "Morning Run",
            "distance": 5000.0,
            "duration": 1800.0,
            "averageHR": 145,
            "maxHR": 175,
            "calories": 400,
        },
        "lastActivities": [
            {
                "activityId": 12345,
                "activityName": "Morning Run",
                "startTime": datetime.now(UTC) - timedelta(days=1),
            },
            {
                "activityId": 12344,
                "activityName": "Walk",
                "startTime": datetime.now(UTC) - timedelta(days=30),
            },
        ],
        "lastWorkout": {"workoutId": 999, "workoutName": "5k Easy"},
        "workouts": [{"workoutId": 999, "workoutName": "5k Easy"}],
        "todayScheduledWorkout": {
            "id": 1774018003,
            "date": "2026-04-26",
            "title": "Benchmark Run",
            "sportTypeKey": "running",
            "workoutId": 1694501256,
            "atpPlanId": 1789148356,
            "protectedWorkoutSchedule": True,
        },
        "nextScheduledWorkout": {
            "id": 1774018003,
            "date": "2026-04-26",
            "title": "Benchmark Run",
            "sportTypeKey": "running",
            "workoutId": 1694501256,
            "atpPlanId": 1789148356,
            "protectedWorkoutSchedule": True,
        },
        "scheduledWorkouts": [
            {
                "id": 1774018003,
                "date": "2026-04-26",
                "title": "Benchmark Run",
                "sportTypeKey": "running",
                "workoutId": 1694501256,
                "atpPlanId": 1789148356,
                "protectedWorkoutSchedule": True,
            }
        ],
        "trainingPlanGoalEvent": {
            "eventName": "5K Plan",
            "date": "2026-11-21",
            "eventType": "running",
            "targetDistance": 5.0,
            "targetDistanceUnit": "kilometer",
            "trainingPlanType": "COACH_ATP",
            "projectedRaceTimeDurationSeconds": 1829,
            "predictedRaceTimeDurationSeconds": 2101,
            "enrollmentTime": "2026-09-11T12:39:16.350",
            "primaryEvent": False,
            "race": True,
        },
        "upcomingEvents": [
            {
                "eventName": "5K Plan",
                "date": "2026-11-21",
                "eventType": "running",
                "targetDistance": 5.0,
                "targetDistanceUnit": "kilometer",
                "primaryEvent": False,
                "race": True,
            },
            {
                "eventName": "City Marathon",
                "date": "2027-04-11",
                "eventType": "running",
                "targetDistance": 42.195,
                "targetDistanceUnit": "kilometer",
                "primaryEvent": True,
                "race": True,
            },
        ],
    }


def mock_training_data() -> dict:
    """Sample data for TrainingCoordinator (fetch_training_data output)."""
    return {
        "trainingReadiness": {"score": 72, "level": "GOOD", "recoveryTime": 786},
        "trainingStatusPhrase": "Productive",
        "trainingStatus": {
            "mostRecentTrainingStatus": {
                "latestTrainingStatusData": {
                    "123456789": {
                        "calendarDate": "2026-04-26",
                        "trainingStatus": 7,
                        "trainingStatusFeedbackPhrase": "PRODUCTIVE_3",
                        "sport": "RUNNING",
                    }
                }
            }
        },
        "vo2MaxValue": 37.0,
        "vo2MaxPreciseValue": 37.1,
        "vo2MaxCyclingValue": 41.0,
        "heatAcclimationPercentage": 35,
        "heatAcclimationTrend": "ACCLIMATIZING",
        "altitudeAcclimation": 1200,
        "altitudeAcclimationTrend": None,
        "currentAltitude": 1500,
        "morningTrainingReadiness": {
            "score": 68,
            "level": "FAIR",
            "sleepScore": 82,
            "recoveryScore": 70,
            "hrvStatus": "BALANCED",
        },
        "enduranceScore": {"overallScore": 45, "runningScore": 50},
        "hillScore": {"overallScore": 30, "cyclingScore": 25},
        "lactateThreshold": {"hearRate": 162, "speed": 3.2},
        "hrvStatusText": "Balanced",
        "hrvWeeklyAvg": 45,
        "hrvLastNightAvg": 42,
        "hrvLastNight5MinHigh": 65,
        "hrvBaselineLowUpper": 40,
        "hrvStatus": {
            "status": "BALANCED",
            "weeklyAvg": 45,
            "lastNightAvg": 42,
            "lastNight5MinHigh": 65,
            "baseline": {"lowUpper": 40, "balancedLow": 35, "balancedUpper": 55},
        },
    }


def mock_body_data() -> dict:
    """Sample data for BodyCoordinator (fetch_body_data output)."""
    return {
        "weightKg": 75.0,
        "timestampGMT": 1792329232000,
        "date": 1792336432000,
        "bmi": 24.5,
        "bodyFat": 18.5,
        "bodyWater": 60.0,
        "boneMassKg": 3.2,
        "muscleMassKg": 35.0,
        "metabolicAge": 32,
        "physiqueRating": 5,
        "visceralFat": 8.0,
        "fitnessAge": 30,
        "chronologicalAge": 35,
        "achievableFitnessAge": 27,
        "previousFitnessAge": 31,
        "components": {
            "vigorousDaysAvg": {
                "value": 0.3,
                "targetValue": 3,
                "potentialAge": 54.0,
                "priority": 2,
                "stale": False,
                "numOfWeeksForIm": 6,
            },
            "vigorousMinutesAvg": {
                "value": 5.6,
                "targetValue": 75,
                "potentialAge": 54.0,
                "priority": 1,
                "stale": False,
                "numOfWeeksForIm": 6,
            },
            "rhr": {"value": 52, "stale": False},
        },
        "valueInML": 1500,
        "goalInML": 2000,
        "dailyAverageInML": 1800,
        "sweatLossInML": 400,
        "activityIntakeInML": 200,
    }


def mock_goals_data() -> dict:
    """Sample data for GoalsCoordinator (fetch_goals_data output)."""
    return {
        "badges": [
            {
                "badgeName": "First 5K",
                "badgePoints": 100,
                "badgeEarnedDate": "2024-01-01T00:00:00",
                "badgeEarnedNumber": 1,
            },
        ],
        "userPoints": 500,
        "userLevel": 5,
        "lifetimeTotalsHidden": False,
        "lifetimeTotals": {
            "totalSteps": 10428222,
            "totalDistance": 8123456.0,
            "totalCalories": 4567890,
            "totalActiveDays": 2350,
        },
        "activeGoals": [
            {
                "name": "Run 100km",
                "type": "distance",
                "distanceInMeters": 100000,
                "startDate": "2026-01-01",
                "endDate": "2026-03-31",
                "activityType": "running",
                "period": "monthly",
                "progress": {"percent": 45},
            }
        ],
        "futureGoals": [],
        "goalsHistory": [],
    }


def mock_gear_data() -> dict:
    """Sample data for GearCoordinator (fetch_gear_data output)."""
    return {
        "gearStats": [
            {
                "uuid": "gear-uuid-1",
                "gearUuid": "gear-uuid-1",
                "gearName": "Running Shoes",
                "gearTypeName": "Shoes",
                "totalDistance": 500000.0,
                "totalDurationSeconds": 180000,
                "totalActivities": 50,
                "daysUsed": 45,
                "notes": "Race shoes",
                "dateBegin": "2023-01-01",
                "dateEnd": None,
                "gearMakeName": "Nike",
                "gearModelName": "Pegasus",
                "customMakeModel": "Nike Pegasus",
                "gearStatusName": "active",
                "maximumMeters": 800000,
                "maximumSeconds": None,
                "defaultForActivity": ["running"],
            }
        ],
        "nextAlarm": ["2026-01-25T06:30:00+00:00"],
        "solarIntensity": [
            {
                "deviceId": 123456,
                "deviceName": "Instinct 2X Solar",
                "solarUtilization": 42.5,
                "activityTimeGainMs": 60000,
                "readingTimestampGmt": "2026-01-24T10:00:00.0",
                "avgSolarUtilization": 31.8,
                "totalActivityTimeGainMinutes": 15,
            }
        ],
        "devices": [
            {
                "deviceId": 123456,
                "unitId": 123456,
                "displayName": "Instinct 2X Solar",
                "productDisplayName": "Instinct 2X Solar",
                "applicationKey": "instinct2xsolar",
                "serialNumber": "ABC123456",
                "partNumber": "006-B1234-00",
                "productSku": "010-02805-00",
                "imageUrl": "https://example.com/instinct.png",
                "primary": True,
                "primaryActivityTrackerIndicator": True,
                "deviceCategories": ["FITNESS", "WELLNESS"],
                "wifi": True,
            }
        ],
        "lastUsedDevice": {
            "userDeviceId": 123456,
            "lastUsedDeviceApplicationKey": "instinct2xsolar",
            "lastUsedDeviceName": "Instinct 2X Solar",
            "lastSyncTime": datetime(2026, 1, 24, 10, 30, tzinfo=UTC),
            "imageUrl": "https://example.com/instinct.png",
        },
        "sensors": [
            {
                "deviceId": 111,
                "sensorType": "HEART_RATE",
                "batteryStatus": "good",
                "batteryLevel": 82,
            }
        ],
    }


def mock_blood_pressure_data() -> dict:
    """Sample data for BloodPressureCoordinator."""
    return {
        "bpSystolic": 120,
        "bpDiastolic": 80,
        "bpPulse": 70,
        "bpMeasurementTime": "2026-01-24T08:00:00",
        "bpCategory": 1,
        "bpCategoryName": "NORMAL",
    }


def mock_menstrual_data() -> dict:
    """Sample data for MenstrualCoordinator."""
    return {
        "menstrualData": {
            "daySummary": {
                "startDate": "2026-01-20",
                "dayInCycle": 18,
                "periodLength": 4,
                "currentPhase": 4,
                "lengthOfCurrentPhase": 12,
                "lengthOfFertileWindow": 7,
                "daysUntilNextPhase": 10,
                "predictedCycleLength": 28,
                "educationContentMod": 11,
                "fertileWindowStart": 2,
                "lutealPhaseStart": 12,
                "cycleType": "REGULAR",
                "predictedCycle": False,
            },
            "dayLog": {
                "userProfilePk": 111111,
                "calendarDate": "2026-06-01",
                "symptoms": ["ACNE"],
                "moods": ["FINE"],
                "discharge": ["NO_DISCHARGE"],
                "flow": "HEAVY",
                "sexDrive": "LOW",
                "sexualActivity": "PROTECTED",
                "notes": "Some note",
                "reportTimestamp": "2026-06-01T09:03:38.456",
                "hasBabyMovement": False,
                "ovulationDay": True,
            },
        },
        "menstrualCalendar": {
            "cycleSummaries": [
                {
                    "startDate": "2025-11-29",
                    "periodLength": 5,
                    "fertileWindowStart": 9,
                    "lengthOfFertileWindow": 5,
                    "educationContentMod": 9,
                    "predictedCycle": False,
                },
                {
                    "startDate": "2025-12-26",
                    "periodLength": 4,
                    "educationContentMod": 10,
                    "lutealPhaseStart": 11,
                    "predictedCycle": False,
                },
                {
                    "startDate": "2026-01-19",
                    "periodLength": 6,
                    "educationContentMod": 11,
                    "lutealPhaseStart": 12,
                    "predictedCycle": False,
                },
                {
                    "startDate": "2026-03-05",
                    "periodLength": 5,
                    "educationContentMod": 12,
                    "lutealPhaseStart": 12,
                    "predictedCycle": True,
                },
                {
                    "startDate": "2026-02-14",
                    "periodLength": 5,
                    "educationContentMod": 12,
                    "lutealPhaseStart": 12,
                    "predictedCycle": True,
                },
            ],
            "loggedSymptomDays": ["2025-12-19", "2026-01-25"],
            "loggedOvulationDays": [],
            "loggedNoteDays": [],
        },
    }


def mock_nutrition_data() -> dict:
    """Sample data for NutritionCoordinator (fetch_nutrition_data output)."""
    return {
        "nutritionConsumedCalories": 1850,
        "nutritionConsumedProtein": 112.5,
        "nutritionConsumedFat": 62.0,
        "nutritionConsumedCarbs": 198.4,
        "nutritionCalorieGoal": 2400,
        "nutritionProteinGoal": 140.0,
        "nutritionFatGoal": 80.0,
        "nutritionCarbsGoal": 270.0,
        "nutritionRemainingCalories": 550,
        "nutritionLoggedEntries": 4,
        "nutritionLastLoggedTime": datetime(2026, 7, 5, 12, 30, tzinfo=UTC),
        "nutritionMeals": [
            {
                "meal": "Breakfast",
                "calories": 520,
                "protein": 28.0,
                "fat": 18.0,
                "carbs": 60.0,
                "entries": 2,
            },
            {
                "meal": "Lunch",
                "calories": 830,
                "protein": 54.5,
                "fat": 30.0,
                "carbs": 88.4,
                "entries": 1,
            },
            {
                "meal": "Snacks",
                "calories": 500,
                "protein": 30.0,
                "fat": 14.0,
                "carbs": 50.0,
                "entries": 1,
            },
        ],
    }


def mock_move_iq_data() -> dict:
    """Sample data for MoveIQCoordinator (fetch_move_iq_data output)."""
    ride = {
        "calendarDate": date(2026, 7, 5),
        "activityType": "cycling",
        "activitySubType": None,
        "startTime": datetime(2026, 7, 5, 16, 25, tzinfo=UTC),
        "endTime": datetime(2026, 7, 5, 16, 42, tzinfo=UTC),
        "durationMinutes": 17,
    }
    walk = {
        "calendarDate": date(2026, 7, 5),
        "activityType": "walking",
        "activitySubType": None,
        "startTime": datetime(2026, 7, 5, 10, 0, tzinfo=UTC),
        "endTime": datetime(2026, 7, 5, 10, 31, tzinfo=UTC),
        "durationMinutes": 31,
    }
    run = {
        "calendarDate": date(2026, 7, 3),
        "activityType": "running",
        "activitySubType": None,
        "startTime": datetime(2026, 7, 3, 6, 0, tzinfo=UTC),
        "endTime": datetime(2026, 7, 3, 6, 40, tzinfo=UTC),
        "durationMinutes": 40,
    }
    return {
        "moveIqEvents": [ride, walk, run],
        "lastMoveIqEvent": ride,
        "moveIqToday": {
            "count": 2,
            "minutes": 48,
            "byType": {
                "cycling": {"count": 1, "minutes": 17},
                "walking": {"count": 1, "minutes": 31},
            },
        },
        "moveIqLast7Days": {
            "count": 3,
            "minutes": 88,
            "byType": {
                "cycling": {"count": 1, "minutes": 17},
                "running": {"count": 1, "minutes": 40},
                "walking": {"count": 1, "minutes": 31},
            },
        },
    }


# ── Real Home Assistant setup ────────────────────────────────────────────────


@pytest.fixture
def ha_environment(hass, enable_custom_integrations) -> Generator[None]:
    """Let the integration load in tests without the frontend/http stack.

    The manifest depends on frontend and http (for the route-map card); the
    test environment has no hass_frontend package. They are marked loaded and
    the two calls the integration makes into them are stubbed.
    """
    del enable_custom_integrations  # requested only so the custom integration loads
    hass.config.components.update({"frontend", "http"})
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    with patch("custom_components.garmin_connect.add_extra_js_url"):
        yield


@pytest.fixture
async def init_integration(
    hass,
    ha_environment: None,
    mock_config_entry: MockConfigEntry,
    mock_auth: MagicMock,
    mock_client: MagicMock,
) -> MockConfigEntry:
    """Set up the integration through Home Assistant with a mocked ha-garmin client."""
    mock_client.today.return_value = date(2026, 1, 15)
    mock_client.get_daily_summary = AsyncMock(return_value={})
    mock_client.get_sleep_data = AsyncMock(return_value={})
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return mock_config_entry
