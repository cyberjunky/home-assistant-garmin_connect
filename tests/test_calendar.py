"""Tests for Garmin Connect calendar platform."""

from datetime import UTC, date, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest

from custom_components.garmin_connect.calendar import (
    GarminScheduledWorkoutsCalendar,
    _event_from_goal,
    _event_from_workout,
    async_setup_entry,
)

from .conftest import mock_activity_data


def test_event_from_workout_builds_all_day_event() -> None:
    """A workout item becomes an all-day CalendarEvent (end is exclusive)."""
    workout = {
        "id": 1774018003,
        "date": "2026-09-12",
        "title": "Benchmark Run",
        "sportTypeKey": "running",
    }
    event = _event_from_workout(workout)
    assert event is not None
    assert event.start == date(2026, 9, 12)
    assert event.end == date(2026, 9, 13)
    assert event.summary == "Benchmark Run"
    assert event.description == "running"
    assert event.uid == "1774018003"


def test_event_from_workout_missing_title_falls_back() -> None:
    """A workout with no title still produces an event with a generic summary."""
    event = _event_from_workout({"date": "2026-09-12"})
    assert event is not None
    assert event.summary == "Scheduled workout"
    assert event.uid is None


def test_event_from_workout_returns_none_without_date() -> None:
    assert _event_from_workout({"title": "No Date"}) is None


def test_event_from_workout_returns_none_on_bad_date() -> None:
    assert _event_from_workout({"title": "Bad Date", "date": "not-a-date"}) is None


def test_event_from_goal_builds_all_day_event() -> None:
    """A goal event becomes an all-day CalendarEvent with distance/unit as description."""
    goal = {
        "eventName": "5K Plan",
        "date": "2026-11-21",
        "eventType": "running",
        "targetDistance": 5.0,
        "targetDistanceUnit": "kilometer",
    }
    event = _event_from_goal(goal)
    assert event is not None
    assert event.start == date(2026, 11, 21)
    assert event.end == date(2026, 11, 22)
    assert event.summary == "5K Plan"
    assert event.description == "5.0 kilometer"
    assert event.uid == "goal_5K Plan_2026-11-21"


def test_event_from_goal_returns_none_without_event_name() -> None:
    assert _event_from_goal({"date": "2026-11-21"}) is None


def test_event_from_goal_returns_none_without_date() -> None:
    assert _event_from_goal({"eventName": "5K Plan"}) is None


def test_event_from_goal_returns_none_on_bad_date() -> None:
    """A goal event whose date isn't ISO is skipped rather than raising."""
    assert _event_from_goal({"eventName": "5K Plan", "date": "21-11-2026"}) is None


async def test_bad_goal_date_does_not_hide_other_events() -> None:
    """One upcoming event with a malformed date is dropped; the rest still show."""
    coord = MagicMock()
    coord.data = {
        "upcomingEvents": [
            {"eventName": "Broken Race", "date": "soon"},
            {"eventName": "Parkrun", "date": "2026-11-07"},
        ]
    }
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    events = await calendar.async_get_events(
        None, datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 11, 30, tzinfo=UTC)
    )

    assert [event.summary for event in events] == ["Parkrun"]


async def test_async_setup_entry_adds_calendar_for_activity_coordinator() -> None:
    """Setup adds one calendar, fed by the activity coordinator, keyed on the entry."""
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    added: list = []

    await async_setup_entry(MagicMock(), entry, added.extend)

    assert len(added) == 1
    calendar = added[0]
    assert isinstance(calendar, GarminScheduledWorkoutsCalendar)
    assert calendar.coordinator is entry.runtime_data.activity
    assert calendar.unique_id == "test_entry_id_scheduled_workouts_calendar"


def test_calendar_unavailable_until_first_fetch() -> None:
    coord = MagicMock()
    coord.last_update_success = True
    coord.data = None
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")
    assert calendar.available is False
    coord.data = mock_activity_data()
    assert calendar.available is True


def test_calendar_event_property_uses_next_scheduled_workout() -> None:
    """The entity's `event` (current/next) mirrors nextScheduledWorkout when
    it's sooner than the goal event."""
    coord = MagicMock()
    coord.data = mock_activity_data()
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    event = calendar.event
    assert event is not None
    assert event.summary == "Benchmark Run"


def test_calendar_event_property_prefers_sooner_goal_event() -> None:
    """When the goal event is sooner than the next workout, it wins."""
    coord = MagicMock()
    data = mock_activity_data()
    data["trainingPlanGoalEvent"]["date"] = "2026-01-01"
    coord.data = data
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    event = calendar.event
    assert event is not None
    assert event.summary == "5K Plan"


def test_calendar_event_property_falls_back_to_goal_event_alone() -> None:
    """No scheduled workout, but a goal event -- event must still surface it."""
    coord = MagicMock()
    coord.data = {
        "nextScheduledWorkout": {},
        "trainingPlanGoalEvent": {"eventName": "5K Plan", "date": "2026-11-21"},
    }
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    event = calendar.event
    assert event is not None
    assert event.summary == "5K Plan"


async def test_calendar_get_events_filters_by_range() -> None:
    """async_get_events only returns workouts within [start, end)."""
    coord = MagicMock()
    coord.data = {
        "scheduledWorkouts": [
            {"date": "2026-09-12", "title": "In Range"},
            {"date": "2026-10-01", "title": "Out Of Range"},
        ]
    }
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    start = datetime(2026, 9, 1, tzinfo=UTC)
    end = datetime(2026, 9, 30, tzinfo=UTC)
    events = await calendar.async_get_events(None, start, end)

    assert len(events) == 1
    assert events[0].summary == "In Range"


async def test_calendar_get_events_empty_when_no_data() -> None:
    coord = MagicMock()
    coord.data = {}
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    start = datetime(2026, 9, 1, tzinfo=UTC)
    end = datetime(2026, 9, 30, tzinfo=UTC)
    assert await calendar.async_get_events(None, start, end) == []


async def test_calendar_get_events_includes_goal_event_in_range() -> None:
    """The goal event surfaces in async_get_events alongside workouts."""
    coord = MagicMock()
    coord.data = {
        "scheduledWorkouts": [{"date": "2026-11-05", "title": "Taper Run"}],
        "trainingPlanGoalEvent": {"eventName": "5K Plan", "date": "2026-11-21"},
    }
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    start = datetime(2026, 11, 1, tzinfo=UTC)
    end = datetime(2026, 11, 30, tzinfo=UTC)
    events = await calendar.async_get_events(None, start, end)

    summaries = {event.summary for event in events}
    assert summaries == {"Taper Run", "5K Plan"}


async def test_calendar_get_events_excludes_goal_event_out_of_range() -> None:
    """The goal event is filtered out like any other event when outside [start, end)."""
    coord = MagicMock()
    coord.data = {
        "scheduledWorkouts": [],
        "trainingPlanGoalEvent": {"eventName": "5K Plan", "date": "2026-11-21"},
    }
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    start = datetime(2026, 9, 1, tzinfo=UTC)
    end = datetime(2026, 9, 30, tzinfo=UTC)
    assert await calendar.async_get_events(None, start, end) == []


async def test_calendar_get_events_includes_upcoming_events_once() -> None:
    """upcomingEvents show up too; the goal event, also listed there, appears once."""
    coord = MagicMock()
    coord.data = mock_activity_data()
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    start = datetime(2026, 11, 1, tzinfo=UTC)
    end = datetime(2027, 5, 1, tzinfo=UTC)
    events = await calendar.async_get_events(None, start, end)

    assert sorted(event.summary for event in events) == ["5K Plan", "City Marathon"]


def test_calendar_event_property_uses_upcoming_event_without_goal() -> None:
    """With no workout or goal event, the next upcoming event is the current event."""
    coord = MagicMock()
    coord.data = {
        "upcomingEvents": [
            {"eventName": "Half Marathon", "date": "2027-03-01"},
            {"eventName": "10K", "date": "2026-12-12"},
        ]
    }
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")
    assert calendar.event is not None
    assert calendar.event.summary == "10K"


async def test_calendar_get_events_includes_upcoming_events() -> None:
    """Upcoming races show up; the goal event, also an upcoming event, appears once."""
    coord = MagicMock()
    goal = {"eventName": "5K Plan", "date": "2026-11-21", "eventType": "running"}
    coord.data = {
        "scheduledWorkouts": [],
        "trainingPlanGoalEvent": goal,
        "upcomingEvents": [
            goal,
            {"eventName": "Parkrun", "date": "2026-11-07", "eventType": "running"},
            {"eventName": "Marathon", "date": "2027-04-18", "eventType": "running"},
        ],
    }
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    start = datetime(2026, 11, 1, tzinfo=UTC)
    end = datetime(2026, 11, 30, tzinfo=UTC)
    events = await calendar.async_get_events(None, start, end)

    assert sorted(event.summary for event in events) == ["5K Plan", "Parkrun"]


def test_calendar_event_property_considers_upcoming_events() -> None:
    """A race sooner than the next workout and the goal event is the next event."""
    coord = MagicMock()
    coord.data = {
        "nextScheduledWorkout": {"date": "2026-11-10", "title": "Easy Run"},
        "trainingPlanGoalEvent": {"eventName": "5K Plan", "date": "2026-11-21"},
        "upcomingEvents": [{"eventName": "Parkrun", "date": "2026-11-07"}],
    }
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    event = calendar.event
    assert event is not None
    assert event.summary == "Parkrun"


@pytest.mark.parametrize(
    ("extra", "description"),
    [
        ({"estimatedDurationInSecs": 2400}, "Duration 40:00"),
        ({"estimatedDurationInSecs": 5400.0}, "Duration 1:30:00"),
        (
            {
                "estimatedDurationInSecs": 2400,
                "workoutSteps": [{"stepType": "warmup", "endCondition": "lap.button"}],
            },
            "Duration 40:00\nWarm-up until lap press",
        ),
        ({"estimatedDurationInSecs": None}, "running"),
        ({"estimatedDurationInSecs": 0}, "running"),
    ],
)
def test_workout_description_has_the_duration(extra: dict[str, Any], description: str) -> None:
    """The estimated duration comes first; without it the description is as before."""
    event = _event_from_workout(
        {"date": "2026-10-31", "title": "Threshold", "sportTypeKey": "running", **extra}
    )
    assert event is not None
    assert event.description == description


async def test_calendar_workout_description_lists_steps():
    """The next workout's steps describe its calendar event; others keep their sport."""
    coord = MagicMock()
    next_workout = {
        "id": 1,
        "date": "2026-10-30",
        "title": "Run Workout",
        "sportTypeKey": "running",
        "workoutSteps": [
            {"stepType": "warmup", "endCondition": "lap.button"},
            {"stepType": "interval", "endCondition": "distance", "endConditionValue": 1000.0},
        ],
    }
    coord.data = {
        "nextScheduledWorkout": next_workout,
        "scheduledWorkouts": [
            {k: v for k, v in next_workout.items() if k != "workoutSteps"},
            {"id": 2, "date": "2026-10-31", "title": "Long Run", "sportTypeKey": "running"},
        ],
    }
    calendar = GarminScheduledWorkoutsCalendar(coord, "entry_id")

    events = await calendar.async_get_events(
        None, datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 11, 30, tzinfo=UTC)
    )

    descriptions = {event.summary: event.description for event in events}
    assert descriptions == {
        "Run Workout": "Warm-up until lap press\nInterval 1.00 km",
        "Long Run": "running",
    }
    assert calendar.event is not None
    assert calendar.event.description == "Warm-up until lap press\nInterval 1.00 km"
