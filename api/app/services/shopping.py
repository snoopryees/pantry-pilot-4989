"""When the next shopping trip is, worked out from a regular shopping day and the receipts.

- The user picks a usual weekday and how often they shop: every 1 to 4 weeks (4 is "about once a
  month"). The next trip is that many weeks after the last one, on that weekday.
- A receipt is a trip on its purchase date. A trip up to EARLY_DAYS before the next one is due
  counts as that trip (shopping early moves the schedule on), and so does any trip after it is due
  (shopping late). A receipt earlier than that is a top-up, like a quick milk run between big
  shops, and doesn't move the schedule. "I went shopping" always counts as the trip.
- If the due day passes with no trip, the trip is overdue: plan as if it happens tomorrow, until a
  trip is recorded.
- A date the user picks overrides all of this, until that date passes or a trip is recorded on or
  after the day they picked it.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

EARLY_DAYS = 3  # every day is within 3 days of some usual shopping weekday
MAX_EVERY_WEEKS = 4

TripStatus = Literal["scheduled", "override", "overdue", "none"]


@dataclass(frozen=True)
class Trip:
    next_trip: date | None
    status: TripStatus
    last_trip: date | None = None  # the last trip that counted (top-ups don't)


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
    receipts: Iterable[date] = (),
    every_weeks: int = 1,
    manual_trip: date | None = None,
    override: date | None = None,
    override_saved_on: date | None = None,
) -> Trip:
    """The next shopping trip and why it's that day.

    `receipts` are the purchase dates of food added from receipts. `manual_trip` is the last
    "I went shopping", which always counts as a trip.
    """
    trips = sorted({d for d in receipts if d <= today})
    manual = manual_trip if manual_trip is not None and manual_trip <= today else None
    newest = max((d for d in (*trips[-1:], manual) if d is not None), default=None)

    if override is not None and override >= today:
        shopped_since = (
            newest is not None and override_saved_on is not None and newest >= override_saved_on
        )
        if not shopped_since:
            return Trip(override, "override", newest)
    if weekday is None:
        return Trip(None, "none", newest)

    period = timedelta(weeks=max(1, min(every_weeks, MAX_EVERY_WEEKS)))
    due: date | None = None
    last: date | None = None
    for day in sorted({*trips, *([manual] if manual else [])}):
        is_top_up = due is not None and day < due - timedelta(days=EARLY_DAYS) and day != manual
        if is_top_up:
            continue
        due = covered_day(day, weekday) + period
        last = day

    if due is None:  # no trips recorded yet, so nothing can be overdue
        return Trip(next_weekday(today, weekday), "scheduled", None)
    if due >= today:
        return Trip(due, "scheduled", last)
    return Trip(today + timedelta(days=1), "overdue", last)
