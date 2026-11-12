"""When the next shopping trip is, worked out from a weekly shopping day and the receipts.

- The user picks a usual weekday. The next trip is the next one of those days.
- A receipt is a trip on its purchase date. A trip up to EARLY_DAYS before the usual day counts as
  that week's trip (shopping early moves the next trip to the following week). A trip a few days
  after the usual day counts as that week's late trip.
- If the usual day passes with no receipt (or "I went shopping"), the trip is overdue: plan as if
  it happens tomorrow, until a trip is recorded.
- A date the user picks overrides all of this, until that date passes or a trip is recorded on or
  after the day they picked it.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

EARLY_DAYS = 3  # with a weekly schedule, every day is within 3 days of a shopping day

TripStatus = Literal["scheduled", "override", "overdue", "none"]


@dataclass(frozen=True)
class Trip:
    next_trip: date | None
    status: TripStatus


def next_weekday(day: date, weekday: int) -> date:
    """The first date on or after `day` that falls on `weekday` (0 is Monday)."""
    return day + timedelta(days=(weekday - day.weekday()) % 7)


def covered_day(trip: date, weekday: int) -> date:
    """The usual shopping day that a trip on `trip` stands in for: the nearest one."""
    early_by = (weekday - trip.weekday()) % 7
    if early_by <= EARLY_DAYS:
        return trip + timedelta(days=early_by)
    return trip - timedelta(days=7 - early_by)


def next_trip(
    today: date,
    weekday: int | None,
    last_trip: date | None,
    override: date | None = None,
    override_saved_on: date | None = None,
) -> Trip:
    """The next shopping trip and why it's that day."""
    if override is not None and override >= today:
        shopped_since = (
            last_trip is not None
            and override_saved_on is not None
            and last_trip >= override_saved_on
        )
        if not shopped_since:
            return Trip(override, "override")
    if weekday is None:
        return Trip(None, "none")
    if last_trip is None:  # no trips recorded yet, so nothing can be overdue
        return Trip(next_weekday(today, weekday), "scheduled")
    due = covered_day(last_trip, weekday) + timedelta(days=7)
    if due >= today:
        return Trip(due, "scheduled")
    return Trip(today + timedelta(days=1), "overdue")
