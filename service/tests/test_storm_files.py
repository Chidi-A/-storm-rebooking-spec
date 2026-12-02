"""Runs the real storm files when CANCELLED_BOOKINGS_CSV and FLIGHT_AVAILABILITY_CSV are set."""

import os
from pathlib import Path

import pytest

from conftest import POLICY
from rebooking.loading import BOOKING_COLUMNS, FLIGHT_COLUMNS, parse_csv
from rebooking.output import run_rebooking

BOOKINGS = os.environ.get("CANCELLED_BOOKINGS_CSV")
FLIGHTS = os.environ.get("FLIGHT_AVAILABILITY_CSV")


@pytest.mark.skipif(not (BOOKINGS and FLIGHTS), reason="storm CSV paths not set")
def test_every_booking_gets_exactly_one_object():
    bookings = parse_csv(Path(BOOKINGS).read_text(), BOOKING_COLUMNS)
    flights = parse_csv(Path(FLIGHTS).read_text(), FLIGHT_COLUMNS)
    outcome = run_rebooking(bookings, flights, POLICY)

    ids = [r.booking_id for r in outcome.bookings]
    assert len(ids) == len(set(ids)) == len(bookings.records) + len(bookings.malformed)
    assert sum(outcome.summary["counts_by_status"].values()) == len(ids)
    assert "WN1154,LAS,DEN,2026" in [q["raw_line"] for q in outcome.summary["quarantined_seat_rows"]]
    for res in outcome.bookings:
        assert len(res.options) <= 3
        assert (res.status == "manual_review") == (res.options == [])
