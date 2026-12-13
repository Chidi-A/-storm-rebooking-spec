"""Candidate flight eligibility. Deterministic and upstream of all matching."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from . import reasons as R
from .loading import Booking, Flight, ParsedTable, Policy, to_flight

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class QuarantinedRow:
    flight_no: str | None
    origin_airport: str | None
    destination_airport: str | None
    line_number: int | None
    raw_line: str
    reason: str = R.MALFORMED_ROW


def _cell(cells: list[str], index: int) -> str | None:
    return cells[index].strip().upper() or None if len(cells) > index else None


def prepare_flights(table: ParsedTable) -> tuple[list[Flight], list[QuarantinedRow]]:
    """Typed flights plus quarantined rows. Quarantined rows are logged raw and never repaired."""
    flights: list[Flight] = []
    quarantined: list[QuarantinedRow] = []
    for line in table.malformed:
        quarantined.append(
            QuarantinedRow(
                flight_no=_cell(line.cells, 0),
                origin_airport=_cell(line.cells, 1),
                destination_airport=_cell(line.cells, 2),
                line_number=line.line_number,
                raw_line=line.raw_line,
            )
        )
    for record in table.records:
        flight = to_flight(record)
        if flight is not None:
            flights.append(flight)
            continue
        v = record.values
        quarantined.append(
            QuarantinedRow(
                flight_no=(v.get("flight_no") or "").strip().upper() or None,
                origin_airport=(v.get("origin_airport") or "").strip().upper() or None,
                destination_airport=(v.get("destination_airport") or "").strip().upper() or None,
                line_number=record.line_number,
                raw_line=record.raw_line,
            )
        )
    for row in quarantined:
        log.warning("quarantined %s line %s: %s", R.MALFORMED_ROW, row.line_number, row.raw_line)
    return flights, quarantined


def flight_exclusion(flight: Flight) -> str | None:
    """Exclusions that hold for every booking."""
    if flight.flight_status == "cancelled":
        return R.CANCELLED
    if flight.open_seats_total == 0:
        return R.NO_CAPACITY
    return None


def is_operating(flight: Flight) -> bool:
    """A full flight is still operating; only a cancelled one is not."""
    return flight.flight_status != "cancelled"


def same_route(origin: str | None, destination: str | None, booking: Booking) -> bool:
    return origin == booking.origin_airport and destination == booking.destination_airport


def candidate_exclusion(flight: Flight, booking: Booking, policy: Policy) -> str | None:
    """First failing candidate rule (spec R-10 to R-13) for a flight on the booking's route.

    Seat count is not a candidate rule: a flight too small for the whole party
    can still carry part of a split (R-22).
    """
    reason = flight_exclusion(flight)
    if reason:
        return reason
    if flight.flight_status not in policy.usable_flight_status:
        return R.UNUSABLE_STATUS
    day = flight.departure.date()
    if day < policy.travel_window_from or day > policy.travel_window_to:
        return R.OUTSIDE_TRAVEL_WINDOW
    if flight.departure < booking.earliest_acceptable_departure:
        return R.BEFORE_EARLIEST_ACCEPTABLE
    return None
