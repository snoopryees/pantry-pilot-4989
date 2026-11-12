"""The next-trip rules in app/services/shopping.py, on fixed dates."""

from datetime import date, timedelta

import pytest

from app.services.shopping import covered_day, next_trip, next_weekday

WED = 2
MON_16 = date(2026, 11, 16)  # a Monday
WED_18 = date(2026, 11, 18)  # a Wednesday


def days(n: int, from_: date = WED_18) -> date:
    return from_ + timedelta(days=n)


def when(trip) -> tuple:
    return (trip.next_trip, trip.status)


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
    assert when(next_trip(WED_18, None)) == (None, "none")


def test_first_trip_with_none_recorded_is_never_overdue():
    # Thursday, and last Wednesday passed with no receipt.
    assert when(next_trip(days(1), WED)) == (days(7), "scheduled")


@pytest.mark.parametrize("weeks", [1, 2, 3, 4])
def test_the_next_trip_is_that_many_weeks_after_the_last(weeks):
    trip = next_trip(days(2), WED, [WED_18], every_weeks=weeks)
    assert when(trip) == (days(7 * weeks), "scheduled")
    assert trip.last_trip == WED_18


def test_shopping_early_moves_the_next_trip_on():
    assert next_trip(MON_16, WED, [MON_16]).next_trip == days(7)
    two_weekly = next_trip(MON_16, WED, [days(-14), MON_16], every_weeks=2)
    assert two_weekly.next_trip == days(14)


def test_shopping_late_still_counts_for_that_trip():
    trip = next_trip(days(2), WED, [days(2)])  # Friday trip for Wednesday's week
    assert trip.next_trip == days(7)


def test_top_ups_between_trips_dont_move_the_schedule():
    # Every 2 weeks from Wednesday the 18th, so the next trip is due on the 2nd.
    receipts = [WED_18, days(4), days(9)]  # a Sunday and a Friday milk run
    trip = next_trip(days(10), WED, receipts, every_weeks=2)
    assert when(trip) == (days(14), "scheduled")
    assert trip.last_trip == WED_18


def test_a_receipt_three_days_before_the_due_day_is_the_trip():
    trip = next_trip(days(11), WED, [WED_18, days(11)], every_weeks=2)
    assert trip.next_trip == days(28)


def test_i_went_shopping_always_counts_even_mid_cycle():
    trip = next_trip(days(5), WED, [WED_18], every_weeks=2, manual_trip=days(5))
    assert trip.last_trip == days(5)
    assert trip.next_trip == days(7 + 14)  # Monday the 23rd stands in for Wednesday the 25th


def test_the_usual_day_is_still_due_on_the_day_itself():
    assert when(next_trip(days(7), WED, [WED_18])) == (days(7), "scheduled")


def test_a_missed_trip_is_overdue_and_assumed_tomorrow():
    assert when(next_trip(days(8), WED, [WED_18])) == (days(9), "overdue")
    assert when(next_trip(days(15), WED, [WED_18], every_weeks=2)) == (days(16), "overdue")


def test_receipts_dated_in_the_future_are_ignored():
    assert next_trip(WED_18, WED, [days(3)]).last_trip is None


def test_an_override_wins_until_its_date_passes():
    trip = next_trip(WED_18, WED, override=days(3), override_saved_on=WED_18)
    assert when(trip) == (days(3), "override")

    after = next_trip(days(4), WED, override=days(3), override_saved_on=WED_18)
    assert after.status == "scheduled"


def test_a_trip_on_or_after_picking_the_date_ends_the_override():
    trip = next_trip(days(1), WED, [days(1)], override=days(3), override_saved_on=WED_18)
    assert when(trip) == (days(7), "scheduled")


def test_a_trip_before_picking_the_date_keeps_the_override():
    trip = next_trip(days(1), WED, [days(-1)], override=days(3), override_saved_on=WED_18)
    assert when(trip) == (days(3), "override")
