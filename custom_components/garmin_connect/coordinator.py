"""DataUpdateCoordinators for Garmin Connect.

Multiple coordinators allow users to disable entity groups and stop unnecessary API calls.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from ha_garmin import GarminAuth, GarminClient
from ha_garmin.exceptions import GarminAuthError, GarminConnectError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CLIENT_ID,
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL,
    CONF_TOKEN,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# Consecutive empty *calendar days* (not poll cycles - fetch_nutrition_data() always
# queries "today", so multiple same-day polls must not each count) before raising a
# "Connect+ required" repair issue. fetch_nutrition_data() returns {} both when the
# account lacks Connect+ and on transient API errors, so we require a run of empty days
# to rule out a one-off blip. The issue is never raised (and never re-raised) once any
# poll has ever returned real data, since that proves the account IS set up correctly -
# a later gap just means the user hasn't logged food, not that Connect+ is missing.
_NUTRITION_EMPTY_DAY_THRESHOLD = 3


@dataclass
class GarminConnectCoordinators:
    """Container for all Garmin Connect coordinators."""

    core: CoreCoordinator
    activity: ActivityCoordinator
    training: TrainingCoordinator
    body: BodyCoordinator
    goals: GoalsCoordinator
    gear: GearCoordinator
    blood_pressure: BloodPressureCoordinator
    menstrual: MenstrualCoordinator
    nutrition: NutritionCoordinator
    move_iq: MoveIQCoordinator
    is_cn: bool = False
    """China region the client was built for; a change needs a reload."""

    def __iter__(self) -> Iterator[BaseGarminCoordinator]:
        """Iterate over the coordinators."""
        yield from (
            self.core,
            self.activity,
            self.training,
            self.body,
            self.goals,
            self.gear,
            self.blood_pressure,
            self.menstrual,
            self.nutrition,
            self.move_iq,
        )


UPDATE_TIMEOUT = 60


class BaseGarminCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Base class for Garmin Connect coordinators.

    Subclasses only name their data domain and implement ``_fetch``; error
    mapping and token persistence live here.
    """

    config_entry: ConfigEntry
    data_name: str

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: GarminClient,
        auth: GarminAuth,
    ) -> None:
        """Initialize."""
        scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{self.data_name}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.client = client
        self.auth = auth

    @property
    def has_listeners(self) -> bool:
        """Return True if an enabled entity or other listener uses this data."""
        return bool(self._listeners)

    async def _fetch(self) -> dict[str, Any]:
        """Fetch this coordinator's data from Garmin Connect."""
        raise NotImplementedError

    @callback
    def _update_tokens_if_changed(self) -> None:
        """Persist tokens if the library rotated them during a request.

        Runs after every poll, successful or not: a token refresh can
        succeed and the data request still fail, and the new refresh token
        would otherwise be lost on restart. Tokens wiped by a failed
        login are not persisted; reauth replaces them.
        """
        if not self.auth.di_token or not self.auth.di_refresh_token:
            return
        if (
            self.auth.di_token != self.config_entry.data.get(CONF_TOKEN)
            or self.auth.di_refresh_token != self.config_entry.data.get(CONF_REFRESH_TOKEN)
            or self.auth.di_client_id != self.config_entry.data.get(CONF_CLIENT_ID)
        ):
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data={
                    **self.config_entry.data,
                    CONF_TOKEN: self.auth.di_token,
                    CONF_REFRESH_TOKEN: self.auth.di_refresh_token,
                    CONF_CLIENT_ID: self.auth.di_client_id,
                },
            )

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data, mapping library errors to coordinator errors."""
        try:
            async with asyncio.timeout(UPDATE_TIMEOUT):
                return await self._fetch()
        except TimeoutError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_timeout",
                translation_placeholders={
                    "data": self.data_name,
                    "seconds": str(UPDATE_TIMEOUT),
                },
            ) from err
        except GarminAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except GarminConnectError as err:
            _LOGGER.debug("Error fetching %s data: %s", self.data_name, err)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"data": self.data_name, "error": str(err)},
            ) from err
        finally:
            self._update_tokens_if_changed()


# Coordinator context of the latest heart rate sensor: its samples are only
# fetched while it (disabled by default) is enabled.
LATEST_HEART_RATE_CONTEXT = "latest_heart_rate"

# Coordinator context of the Body Battery sensor: the day's samples are only
# fetched while it is enabled.
BODY_BATTERY_CONTEXT = "body_battery"

# Coordinator context of the solar sensors: solar data costs a request per
# device, so it is only fetched while at least one of them is enabled.
SOLAR_CONTEXT = "solar"


def connect_plus_issue_id(entry_id: str) -> str:
    """Repair issue raised while nutrition data needs Garmin Connect+."""
    return f"nutrition_connect_plus_required_{entry_id}"


def lifetime_hidden_issue_id(entry_id: str) -> str:
    """Repair issue raised while the Garmin profile hides lifetime totals."""
    return f"lifetime_totals_hidden_{entry_id}"


# Coordinator context of the lifetime sensors: lifetime totals are only fetched
# while at least one of them (disabled by default) is enabled.
LIFETIME_CONTEXT = "lifetime"

# Coordinator context of the yesterday sensors: yesterday's summary is only
# fetched while at least one of them (disabled by default) is enabled.
YESTERDAY_CONTEXT = "yesterday"

# Core contexts that add API calls to the core fetch.
_CORE_OPT_IN_CONTEXTS = frozenset({LATEST_HEART_RATE_CONTEXT, YESTERDAY_CONTEXT})


def summarize_day(raw: dict[str, Any], day: date) -> dict[str, Any]:
    """Map a raw Garmin daily summary to the 'yesterday*' fields.

    Garmin reports stress as -1/-2 when there isn't enough data; those become None.
    """

    def _stress(value: Any) -> Any:
        return value if isinstance(value, (int, float)) and value >= 0 else None

    def _minutes(seconds: Any) -> Any:
        return round(seconds / 60) if isinstance(seconds, (int, float)) else None

    moderate = raw.get("moderateIntensityMinutes")
    vigorous = raw.get("vigorousIntensityMinutes")
    intensity = (
        (moderate or 0) + (vigorous or 0) * 2
        if moderate is not None or vigorous is not None
        else None
    )
    return {
        "yesterdayDate": raw.get("calendarDate") or day.isoformat(),
        "yesterdayAverageStressLevel": _stress(raw.get("averageStressLevel")),
        "yesterdayMaxStressLevel": _stress(raw.get("maxStressLevel")),
        "yesterdayStressMinutes": _minutes(raw.get("stressDuration")),
        "yesterdayHighStressMinutes": _minutes(raw.get("highStressDuration")),
        "yesterdayRestMinutes": _minutes(raw.get("restStressDuration")),
        "yesterdayBodyBatteryHighest": raw.get("bodyBatteryHighestValue"),
        "yesterdayBodyBatteryLowest": raw.get("bodyBatteryLowestValue"),
        "yesterdayBodyBatteryCharged": raw.get("bodyBatteryChargedValue"),
        "yesterdayBodyBatteryDrained": raw.get("bodyBatteryDrainedValue"),
        "yesterdayRestingHeartRate": raw.get("restingHeartRate"),
        "yesterdayIntensityMinutes": intensity,
        "yesterdayModerateIntensityMinutes": moderate,
        "yesterdayVigorousIntensityMinutes": vigorous,
        "yesterdayActiveCalories": raw.get("activeKilocalories"),
        "yesterdayFloorsAscended": raw.get("floorsAscended"),
    }


# Garmin's sleepLevels activityLevel values.
_SLEEP_STAGES = {0: "deep", 1: "light", 2: "rem", 3: "awake"}


def _time_from_ms(value: Any) -> str | None:
    """Return a Garmin epoch-ms GMT timestamp as ISO 8601 UTC."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC).isoformat()
    except OverflowError, OSError, ValueError:
        return None


def _time_from_text(value: Any) -> str | None:
    """Return a Garmin GMT timestamp like '2026-10-17T03:12:00.0' as ISO 8601 UTC."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC).isoformat()
    return parsed.astimezone(UTC).isoformat()


def _number(value: Any) -> int | float | None:
    """Return value if it is a real number (not a bool), else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def summarize_sleep(raw: dict[str, Any]) -> dict[str, Any]:
    """Map a raw Garmin sleep record to its overnight series.

    Times are ISO 8601 UTC. Samples Garmin could not measure (missing,
    zero or negative readings) are dropped; movement and sleep stages keep 0,
    which is a real value there.
    """

    def _rows(key: str) -> list[dict[str, Any]]:
        items = raw.get(key)
        return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []

    def _points(key: str, time_key: str, value_key: str, parse: Any) -> list[dict[str, Any]]:
        points = []
        for item in _rows(key):
            time = parse(item.get(time_key))
            value = _number(item.get(value_key))
            if time is not None and value is not None and value > 0:
                points.append({"time": time, "value": value})
        return points

    spo2 = []
    for item in _rows("wellnessEpochSPO2DataDTOList"):
        time = _time_from_text(item.get("epochTimestamp"))
        value = _number(item.get("spo2Reading"))
        if time is None or value is None or value <= 0:
            continue
        point: dict[str, Any] = {"time": time, "value": value}
        if (confidence := _number(item.get("readingConfidence"))) is not None:
            point["confidence"] = confidence
        spo2.append(point)

    movement = []
    for item in _rows("sleepMovement"):
        start = _time_from_text(item.get("startGMT"))
        end = _time_from_text(item.get("endGMT"))
        level = _number(item.get("activityLevel"))
        if start is not None and end is not None and level is not None and level >= 0:
            movement.append({"start": start, "end": end, "level": level})

    stages = []
    for item in _rows("sleepLevels"):
        start = _time_from_text(item.get("startGMT"))
        end = _time_from_text(item.get("endGMT"))
        level = _number(item.get("activityLevel"))
        # Stage codes are whole numbers; anything else isn't a stage.
        stage = (
            _SLEEP_STAGES.get(int(level))
            if level is not None and float(level).is_integer()
            else None
        )
        if start is not None and end is not None and stage is not None:
            stages.append({"start": start, "end": end, "stage": stage})

    daily = raw.get("dailySleepDTO") or {}
    return {
        "sleep_start": _time_from_ms(daily.get("sleepStartTimestampGMT")),
        "sleep_end": _time_from_ms(daily.get("sleepEndTimestampGMT")),
        "spo2": spo2,
        "heart_rate": _points("sleepHeartRate", "startGMT", "value", _time_from_ms),
        "respiration": _points(
            "wellnessEpochRespirationDataDTOList",
            "startTimeGMT",
            "respirationValue",
            _time_from_ms,
        ),
        "movement": movement,
        "stages": stages,
        "restless_moments": _points("sleepRestlessMoments", "startGMT", "value", _time_from_ms),
    }


class CoreCoordinator(BaseGarminCoordinator):
    """Coordinator for core data: summary, steps, sleep (~50 sensors).

    Also keeps yesterday's final daily summary (stress, Body Battery, resting
    HR, intensity minutes), so a day isn't lost when the watch only uploads
    after midnight. Only while a yesterday sensor is enabled, and only
    re-fetched when the date rolls or a new watch sync lands: the only times
    those figures can change.
    """

    data_name = "core"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: GarminClient,
        auth: GarminAuth,
    ) -> None:
        """Initialize."""
        super().__init__(hass, entry, client, auth)
        self._yesterday: dict[str, Any] = {}
        self._yesterday_date: date | None = None
        self._yesterday_sync: Any = None

    @property
    def has_opt_in_listeners(self) -> bool:
        """Return True if an enabled sensor needs data beyond the core fetch."""
        return not _CORE_OPT_IN_CONTEXTS.isdisjoint(self.async_contexts())

    async def _fetch(self) -> dict[str, Any]:
        """Fetch core data, plus what the enabled sensors need on top.

        The first refresh runs before the sensors exist. The Body Battery
        sensor is enabled by default, so its samples are asked for then too,
        rather than repeating the whole core fetch for them; the library only
        fetches them again after a new watch sync.
        """
        contexts = set(self.async_contexts())
        data = await self.client.fetch_core_data(
            latest_heart_rate=LATEST_HEART_RATE_CONTEXT in contexts,
            body_battery_timeline=self.data is None or BODY_BATTERY_CONTEXT in contexts,
        )
        if YESTERDAY_CONTEXT not in contexts:
            return data
        try:
            yesterday = await self._yesterday_summary(data.get("lastSyncTimestamp"))
        except GarminConnectError as err:
            _LOGGER.debug("Error fetching yesterday's summary: %s", err)
            yesterday = {}
        return {**data, **yesterday}

    async def _yesterday_summary(self, last_sync: Any) -> dict[str, Any]:
        """Return yesterday's summary, re-fetched on a new day or watch sync.

        A failed or empty fetch leaves the cache as it was, so the next poll
        retries.
        """
        target = self.client.today() - timedelta(days=1)
        if target != self._yesterday_date or last_sync != self._yesterday_sync:
            raw = await self.client.get_daily_summary(target)
            if not raw:
                return {}
            self._yesterday = summarize_day(raw, target)
            self._yesterday_date = target
            self._yesterday_sync = last_sync
        return self._yesterday

    async def async_get_day(self, day: date) -> dict[str, Any]:
        """Return the mapped and raw daily summary for any date."""
        raw = await self.client.get_daily_summary(day)
        fields = {
            key.removeprefix("yesterday")[:1].lower() + key.removeprefix("yesterday")[1:]: value
            for key, value in summarize_day(raw or {}, day).items()
        }
        fields["totalSteps"] = (raw or {}).get("totalSteps")
        fields["totalDistanceMeters"] = (raw or {}).get("totalDistanceMeters")
        return {"summary": fields, "raw": raw or {}}

    async def async_get_sleep(self, day: date) -> dict[str, Any]:
        """Return the overnight series and raw sleep record for any date."""
        raw = await self.client.get_sleep_data(day)
        return {**summarize_sleep(raw or {}), "raw": raw or {}}


class ActivityCoordinator(BaseGarminCoordinator):
    """Coordinator for activity data: activities, workouts (~8 sensors)."""

    data_name = "activity"

    async def _fetch(self) -> dict[str, Any]:
        """Fetch activity data."""
        return await self.client.fetch_activity_data()


class TrainingCoordinator(BaseGarminCoordinator):
    """Coordinator for training data: readiness, status, scores, HRV (~14 sensors)."""

    data_name = "training"

    async def _fetch(self) -> dict[str, Any]:
        """Fetch training data."""
        return await self.client.fetch_training_data()


class BodyCoordinator(BaseGarminCoordinator):
    """Coordinator for body data: weight, hydration, fitness age (~18 sensors)."""

    data_name = "body"

    async def _fetch(self) -> dict[str, Any]:
        """Fetch body data."""
        return await self.client.fetch_body_data()


class GoalsCoordinator(BaseGarminCoordinator):
    """Coordinator for goals data: goals, badges, points (~6 sensors)."""

    data_name = "goals"

    async def _fetch(self) -> dict[str, Any]:
        """Fetch goals data; lifetime totals only if a lifetime sensor is enabled."""
        return await self.client.fetch_goals_data(
            lifetime_totals=LIFETIME_CONTEXT in self.async_contexts()
        )

    @property
    def _lifetime_hidden_issue_id(self) -> str:
        return lifetime_hidden_issue_id(self.config_entry.entry_id)

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch goals data and raise a repair issue while lifetime totals are hidden.

        Garmin refuses them unless "Lifetime Totals" is shown in the user's
        profile; the issue says how, and goes away once they come through or
        the lifetime sensors are disabled.
        """
        data = await super()._async_update_data()
        if data.get("lifetimeTotalsHidden"):
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self._lifetime_hidden_issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="lifetime_totals_hidden",
                translation_placeholders={"title": self.config_entry.title},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, self._lifetime_hidden_issue_id)
        return data


class GearCoordinator(BaseGarminCoordinator):
    """Coordinator for gear data: gear, devices, alarms (static + dynamic sensors)."""

    data_name = "gear"

    async def _fetch(self) -> dict[str, Any]:
        """Fetch gear data; solar data only if a solar sensor is enabled.

        Alarms are resolved in the Home Assistant time zone.
        """
        return await self.client.fetch_gear_data(
            timezone=self.hass.config.time_zone,
            solar=SOLAR_CONTEXT in self.async_contexts(),
        )


class BloodPressureCoordinator(BaseGarminCoordinator):
    """Coordinator for blood pressure data (~4 sensors)."""

    data_name = "blood_pressure"

    async def _fetch(self) -> dict[str, Any]:
        """Fetch blood pressure data."""
        return await self.client.fetch_blood_pressure_data()


class MenstrualCoordinator(BaseGarminCoordinator):
    """Coordinator for menstrual data (~9 sensors, disabled by default)."""

    data_name = "menstrual"

    async def _fetch(self) -> dict[str, Any]:
        """Fetch menstrual data."""
        return await self.client.fetch_menstrual_data()


class NutritionCoordinator(BaseGarminCoordinator):
    """Coordinator for nutrition log data (~11 sensors, disabled by default, Connect+)."""

    data_name = "nutrition"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: GarminClient,
        auth: GarminAuth,
    ) -> None:
        """Initialize."""
        super().__init__(hass, entry, client, auth)
        self._ever_had_data = False
        self._empty_days = 0
        self._last_empty_date: date | None = None

    async def _fetch(self) -> dict[str, Any]:
        """Fetch nutrition data."""
        return await self.client.fetch_nutrition_data()

    @property
    def _connect_plus_issue_id(self) -> str:
        return connect_plus_issue_id(self.config_entry.entry_id)

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch nutrition data and track empty days for the Connect+ repair issue."""
        data = await super()._async_update_data()

        if data:
            # Any real data proves Connect+/nutrition is set up - never warn again,
            # even if the user later goes days without logging food.
            self._ever_had_data = True
            self._empty_days = 0
            self._last_empty_date = None
            ir.async_delete_issue(self.hass, DOMAIN, self._connect_plus_issue_id)
        elif self._ever_had_data:
            pass  # A later gap just means no food was logged, not a missing subscription.
        else:
            today = dt_util.now().date()
            if today != self._last_empty_date:
                self._last_empty_date = today
                self._empty_days += 1
                if self._empty_days == _NUTRITION_EMPTY_DAY_THRESHOLD:
                    ir.async_create_issue(
                        self.hass,
                        DOMAIN,
                        self._connect_plus_issue_id,
                        is_fixable=False,
                        severity=ir.IssueSeverity.WARNING,
                        translation_key="connect_plus_required",
                        translation_placeholders={"title": self.config_entry.title},
                    )
        return data


type GarminConnectConfigEntry = ConfigEntry[GarminConnectCoordinators]


def move_iq_reset_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, str]]:
    """Store the Move IQ reset timestamp for one Garmin account."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}.move_iq_reset", atomic_writes=True)


class MoveIQCoordinator(BaseGarminCoordinator):
    """Coordinator for Move IQ events: activities the watch detects on its own.

    ~6 sensors, disabled by default: only polled while one is enabled.
    """

    data_name = "move_iq"

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client: GarminClient, auth: GarminAuth
    ) -> None:
        """Initialize the coordinator and its reset store."""
        super().__init__(hass, entry, client, auth)
        self._reset_store = move_iq_reset_store(hass, entry.entry_id)

    async def _fetch(self) -> dict[str, Any]:
        """Fetch the last 7 days of Move IQ events and their daily reset time."""
        day_start: datetime | None
        if self.data is None:
            saved = await self._reset_store.async_load()
            day_start = dt_util.parse_datetime(saved["day_start"]) if saved else None
        else:
            day_start = self.data["moveIqDayStart"]

        now = self.client.now()
        target_date = now.date()
        data = await self.client.fetch_move_iq_data(target_date)

        # Local midnight encodes both the Garmin date and the offset first
        # used for that date. Retain it even if the offset changes on reload.
        if day_start is None or day_start.date() != target_date:
            day_start = datetime.combine(target_date, time.min, tzinfo=now.tzinfo)
            await self._reset_store.async_save({"day_start": day_start.isoformat()})
        return {**data, "moveIqDayStart": day_start}
