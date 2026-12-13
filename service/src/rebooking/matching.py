"""Deterministic matching for one booking (spec 5.1 to 5.5). No LLM is involved here."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from . import reasons as R
from .eligibility import QuarantinedRow, candidate_exclusion, is_operating, same_route
from .fares import REASON_FOR_TREATMENT, fare_effect, needs_agent
from .loading import Booking, Flight, Policy
from .splitting import best_split

MAX_OPTIONS = 3


@dataclass
class BookingResult:
    booking_id: str
    status: str
    party_size: int | None
    seats_needed: int | None
    options: list[dict[str, Any]] = field(default_factory=list)
    needs_agent_confirmation: bool = False
    reason_codes: list[str] = field(default_factory=list)
    excluded_flights: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "booking_id": self.booking_id,
            "status": self.status,
            "party_size": self.party_size,
            "seats_needed": self.seats_needed,
            "options": self.options,
            "needs_agent_confirmation": self.needs_agent_confirmation,
            "reason_codes": self.reason_codes,
            "excluded_flights": self.excluded_flights,
        }


def together_key(flight: Flight):
    """Spec 5.4: earliest departure, then largest adjacent block. Weather risk never reranks (R-16)."""
    return (flight.departure, -flight.open_seats_adjacent_max, flight.flight_no)


def _flight_entry(flight: Flight, seats: int) -> dict[str, Any]:
    return {
        "flight_no": flight.flight_no,
        "departure_datetime": flight.departure_datetime,
        "arrival_datetime": flight.arrival.isoformat(timespec="minutes"),
        "seats_assigned": seats,
        "flight_status": flight.flight_status,
        "weather_risk": flight.weather_risk_flag,
        "open_seats_total": flight.open_seats_total,
        "open_seats_adjacent_max": flight.open_seats_adjacent_max,
        "fare_class_open": flight.fare_class_open,
        "base_fare_usd": flight.base_fare_usd,
    }


def _together(booking: Booking, flight: Flight, seats: int) -> dict[str, Any]:
    adjacent = flight.open_seats_adjacent_max >= seats
    return {
        "type": "together",
        "rule": "R-20" if adjacent else "R-21",
        "adjacent": adjacent,
        "flights": [_flight_entry(flight, seats)],
        "group_sizes": [seats],
        "base_fare_usd": flight.base_fare_usd,
        "weather_risk": flight.weather_risk_flag,
        "fare": fare_effect(booking, [flight], seats),
    }


def _split(booking: Booking, plan: list[tuple[Flight, int]], seats: int) -> dict[str, Any]:
    flights = [f for f, _ in plan]
    return {
        "type": "split",
        "rule": "R-22",
        "adjacent": None,
        "flights": [_flight_entry(f, n) for f, n in plan],
        "group_sizes": [n for _, n in plan],
        "base_fare_usd": None,
        "weather_risk": any(f.weather_risk_flag for f in flights),
        "fare": fare_effect(booking, flights, seats),
    }


def _onward_connection_reason(booking: Booking, flights_by_no: dict[str, Flight]) -> str | None:
    """R-14: the number is shown and cannot be checked. A full onward flight still counts as operating."""
    if not booking.onward_connection_flight_no:
        return None
    onward = flights_by_no.get(booking.onward_connection_flight_no)
    if onward is not None and not is_operating(onward):
        return R.ONWARD_CONNECTION_CANCELLED
    return R.ONWARD_CONNECTION_UNVERIFIED


def match_booking(
    booking: Booking,
    flights: list[Flight],
    quarantined: list[QuarantinedRow],
    policy: Policy,
    lap_infant_confirmed: bool = False,
    call_date: date | None = None,
) -> BookingResult:
    """Filters are never relaxed: no together option and no valid split means manual review."""
    lap_infant = lap_infant_confirmed and booking.travels_with_infant and booking.party_size > 1
    seats_needed = booking.party_size - 1 if lap_infant else booking.party_size
    reason_codes: list[str] = []
    excluded: list[dict[str, str]] = []

    def result(status: str, options: list[dict[str, Any]]) -> BookingResult:
        shown = [] if status == "manual_review" else [
            {"rank": i + 1, **o} for i, o in enumerate(options[:MAX_OPTIONS])
        ]
        return BookingResult(
            booking_id=booking.booking_id,
            status=status,
            party_size=booking.party_size,
            seats_needed=seats_needed,
            options=shown,
            needs_agent_confirmation=status == "agent_review",
            reason_codes=list(dict.fromkeys(reason_codes)),
            excluded_flights=sorted(excluded, key=lambda e: (e["flight_no"] or "", e["reason"])),
        )

    if call_date is not None and call_date > policy.waiver_in_force_through:
        reason_codes.append(R.WAIVER_EXPIRED)
        return result("manual_review", [])
    if booking.waiver_eligible is None:
        reason_codes.append(R.WAIVER_ELIGIBLE_MISSING)
        return result("manual_review", [])

    if booking.travels_with_infant:
        reason_codes.append(R.LAP_INFANT_CONFIRMED if lap_infant else R.INFANT_SEAT_UNCONFIRMED)
    onward = _onward_connection_reason(booking, {f.flight_no: f for f in flights})
    if onward:
        reason_codes.append(onward)

    for row in quarantined:
        if same_route(row.origin_airport, row.destination_airport, booking):
            excluded.append({"flight_no": row.flight_no, "reason": R.MALFORMED_ROW})

    candidates: list[Flight] = []
    for flight in flights:
        if not same_route(flight.origin_airport, flight.destination_airport, booking):
            continue
        reason = candidate_exclusion(flight, booking, policy)
        if reason:
            excluded.append({"flight_no": flight.flight_no, "reason": reason})
        else:
            candidates.append(flight)

    together = sorted((f for f in candidates if f.open_seats_total >= seats_needed), key=together_key)
    r20 = next((f for f in together if f.open_seats_adjacent_max >= seats_needed), None)
    if r20 is None:
        reason_codes.append(R.NO_ADJACENT_BLOCK_FOR_PARTY)

    # Step 4: the earliest together option, then the next one. An R-21 flight
    # is shown only when it departs before the R-20 flight.
    shown_together: list[Flight] = []
    if together:
        first = together[0]
        shown_together.append(first)
        if r20 is None:
            second = together[1] if len(together) > 1 else None
        elif first is not r20:
            second = r20
        else:
            later = together[together.index(r20) + 1 :]
            second = next((f for f in later if f.open_seats_adjacent_max >= seats_needed), None)
        if second is not None:
            shown_together.append(second)

    reference = r20 if r20 is not None else (together[0] if together else None)
    plan = best_split(candidates, seats_needed, reference.departure if reference else None)
    if plan is not None and booking.waiver_eligible is False:
        reason_codes.append(R.SPLIT_NOT_COVERED)
        plan = None

    options: list[dict[str, Any]] = []
    if shown_together:
        options.append(_together(booking, shown_together[0], seats_needed))
    if plan is not None:
        options.append(_split(booking, plan, seats_needed))
        reason_codes.append(R.SPLIT_CONSENT_REQUIRED)
    if len(shown_together) > 1:
        options.append(_together(booking, shown_together[1], seats_needed))

    used = {entry["flight_no"] for option in options for entry in option["flights"]}
    for flight in candidates:
        if flight.open_seats_total < seats_needed and flight.flight_no not in used:
            excluded.append({"flight_no": flight.flight_no, "reason": R.INSUFFICIENT_PARTY_CAPACITY})

    if not options:
        reason_codes.append(R.NO_VALID_FLIGHT)
        return result("manual_review", [])

    for option in options:
        treatment = option["fare"]["treatment"]
        if treatment in REASON_FOR_TREATMENT:
            reason_codes.append(REASON_FOR_TREATMENT[treatment])

    agent = (
        plan is not None
        or (booking.travels_with_infant and not lap_infant)
        or any(needs_agent(o["fare"]) for o in options)
    )
    return result("agent_review" if agent else "offered", options)
