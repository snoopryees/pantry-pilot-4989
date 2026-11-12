"""The next-trip rules in app/services/shopping.py, on fixed dates."""

from datetime import date, timedelta

from app.services.shopping import covered_day, next_trip, next_weekday

WED = 2
MON_16 = date(2026, 11, 16)  # a Monday
WED_18 = date(2026, 11, 18)  # a Wednesday


def days(n: int, from_: date = WED_18) -> date:
    return from_ + timedelta(days=n)


def test_test_dates_fall_on_the_days_they_say():
    assert (MON_16.weekday(), WED_18.weekday()) == (0, WED)


def test_next_weekday_counts_today():
    assert next_weekday(WED_18, WED) == WED_18
    assert next_weekday(days(1), WED) == days(7)


def test_a_trip_stands_in_for_the_nearest_usual_day():
    assert covered_day(days(-3), WED) == WED_18  # Sunday, 3 days early
    assert covered_day(days(3), WED) == WED_18  # Saturday, 3 days late
    assert covered_day(days(-4), WED) == days(-7)  # Saturday before: late for last week


def test_no_usual_day_and_no_override_means_no_trip():
    trip = next_trip(WED_18, None, None)
    assert (trip.next_trip, trip.status) == (None, "none")


def test_first_week_with_no_trips_yet_is_never_overdue():
    trip = next_trip(days(1), WED, None)  # Thursday, and last Wednesday passed with no receipt
    assert (trip.next_trip, trip.status) == (days(7), "scheduled")


def test_on_schedule_the_next_trip_is_a_week_after_the_last():
    trip = next_trip(days(2), WED, last_trip=WED_18)
    assert (trip.next_trip, trip.status) == (days(7), "scheduled")


def test_shopping_early_moves_the_next_trip_to_the_following_week():
    trip = next_trip(MON_16, WED, last_trip=MON_16)
    assert trip.next_trip == days(7)


def test_shopping_late_still_counts_for_that_week():
    trip = next_trip(days(2), WED, last_trip=days(2))  # Friday trip for Wednesday's week
    assert trip.next_trip == days(7)


def test_the_usual_day_is_still_due_on_the_day_itself():
    trip = next_trip(days(7), WED, last_trip=WED_18)
    assert (trip.next_trip, trip.status) == (days(7), "scheduled")


def test_a_missed_usual_day_is_overdue_and_assumed_tomorrow():
    trip = next_trip(days(8), WED, last_trip=WED_18)
    assert (trip.next_trip, trip.status) == (days(9), "overdue")


def test_an_override_wins_until_its_date_passes():
    trip = next_trip(WED_18, WED, None, override=days(3), override_saved_on=WED_18)
    assert (trip.next_trip, trip.status) == (days(3), "override")

    after = next_trip(days(4), WED, None, override=days(3), override_saved_on=WED_18)
    assert after.status == "scheduled"


def test_a_trip_on_or_after_picking_the_date_ends_the_override():
    trip = next_trip(days(1), WED, last_trip=days(1), override=days(3), override_saved_on=WED_18)
    assert trip.status == "scheduled"
    assert trip.next_trip == days(7)


def test_a_trip_before_picking_the_date_keeps_the_override():
    trip = next_trip(days(1), WED, last_trip=days(-1), override=days(3), override_saved_on=WED_18)
    assert (trip.next_trip, trip.status) == (days(3), "override")
