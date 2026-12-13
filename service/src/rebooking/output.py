"""Runs every booking and builds the per-booking objects, audit rows and summary."""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Any

from . import reasons as R
from .eligibility import flight_exclusion, prepare_flights
from .loading import ParsedTable, Policy, to_booking
from .matching import BookingResult, match_booking

log = logging.getLogger(__name__)


@dataclass
class RunOutcome:
    bookings: list[BookingResult]
    summary: dict[str, Any]
    audit: list[dict[str, Any]]
    quarantined_rows: list[dict[str, Any]]


def _malformed_booking(booking_id: str) -> BookingResult:
    return BookingResult(
        booking_id=booking_id,
        status="manual_review",
        party_size=None,
        seats_needed=None,
        reason_codes=[R.MALFORMED_ROW],
    )


def run_rebooking(
    bookings_table: ParsedTable,
    flights_table: ParsedTable,
    policy: Policy,
    lap_infant_confirmed: frozenset[str] = frozenset(),
    call_date: date | None = None,
) -> RunOutcome:
    """One object per booking_id, including bookings whose own row is malformed.

    `call_date` drives R-01. The extract has no request date, so without one R-01 is not checked.
    """
    flights, quarantined = prepare_flights(flights_table)

    audit: list[dict[str, Any]] = []
    quarantined_rows: list[dict[str, Any]] = []
    for row in quarantined:
        audit.append({"booking_id": None, "flight_no": row.flight_no, "reason": R.MALFORMED_ROW, "raw_row": row.raw_line})
        quarantined_rows.append(
            {"source": "flight_availability", "key": row.flight_no, "line_number": row.line_number, "raw_line": row.raw_line}
        )
    for flight in flights:
        reason = flight_exclusion(flight)
        if reason:
            audit.append({"booking_id": None, "flight_no": flight.flight_no, "reason": reason, "raw_row": None})

    results: list[BookingResult] = []
    unidentified_booking_rows = 0

    def quarantine_booking(booking_id: str | None, line_number: int | None, raw_line: str) -> None:
        nonlocal unidentified_booking_rows
        log.warning("quarantined %s booking line %s: %s", R.MALFORMED_ROW, line_number, raw_line)
        audit.append({"booking_id": booking_id, "flight_no": None, "reason": R.MALFORMED_ROW, "raw_row": raw_line})
        quarantined_rows.append(
            {"source": "cancelled_bookings", "key": booking_id, "line_number": line_number, "raw_line": raw_line}
        )
        if booking_id:
            results.append(_malformed_booking(booking_id))
        else:
            unidentified_booking_rows += 1

    for line in bookings_table.malformed:
        booking_id = line.cells[0].strip() if line.cells and line.cells[0].strip() else None
        quarantine_booking(booking_id, line.line_number, line.raw_line)

    for record in bookings_table.records:
        booking = to_booking(record)
        if booking is None:
            quarantine_booking((record.values.get("booking_id") or "").strip() or None, record.line_number, record.raw_line)
            continue
        outcome = match_booking(
            booking,
            flights,
            quarantined,
            policy,
            lap_infant_confirmed=booking.booking_id in lap_infant_confirmed,
            call_date=call_date,
        )
        results.append(outcome)
        for entry in outcome.excluded_flights:
            audit.append({"booking_id": booking.booking_id, "flight_no": entry["flight_no"], "reason": entry["reason"], "raw_row": None})

    results.sort(key=lambda r: r.booking_id)

    by_status = Counter({"offered": 0, "agent_review": 0, "manual_review": 0})
    by_reason: Counter[str] = Counter()
    for result in results:
        by_status[result.status] += 1
        by_reason.update(result.reason_codes)
        by_reason.update(e["reason"] for e in result.excluded_flights)
    flight_file = Counter(e["reason"] for e in audit if e["booking_id"] is None and e["flight_no"] is not None)

    summary = {
        "policy_id": policy.policy_id,
        "call_date": call_date.isoformat() if call_date else None,
        "waiver_expiry_checked": call_date is not None,
        "total_bookings": len(results),
        "counts_by_status": dict(by_status),
        "counts_by_reason": dict(sorted(by_reason.items())),
        "flight_file_exclusions": dict(sorted(flight_file.items())),
        "manual_review_booking_ids": [r.booking_id for r in results if r.status == "manual_review"],
        "quarantined_seat_rows": [
            {"flight_no": q["key"], "line_number": q["line_number"], "raw_line": q["raw_line"]}
            for q in quarantined_rows
            if q["source"] == "flight_availability"
        ],
        "quarantined_booking_rows": [
            {"booking_id": q["key"], "line_number": q["line_number"], "raw_line": q["raw_line"]}
            for q in quarantined_rows
            if q["source"] == "cancelled_bookings"
        ],
        "unidentified_booking_rows": unidentified_booking_rows,
    }
    return RunOutcome(results, summary, audit, quarantined_rows)
