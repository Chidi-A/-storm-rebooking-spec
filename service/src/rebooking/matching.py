"""Deterministic matching for one booking. No LLM is involved in anything here."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import reasons as R
from .eligibility import QuarantinedRow, booking_exclusion, is_operating, same_route
from .loading import Booking, Flight, Policy
from .splitting import companion_pairs, must_sit_together, note_is_understood, partition_party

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


def weather_sensitive(booking: Booking) -> bool:
    return booking.travels_with_infant or booking.needs_wheelchair_assist


def rank_key(booking: Booking):
    """Earliest departure first.

    A weather-risk flight drops behind every no-risk flight on the same day.
    For wheelchair or infant bookings it drops behind every no-risk flight in the window.
    """
    sensitive = weather_sensitive(booking)

    def key(flight: Flight):
        risk = int(flight.weather_risk_flag)
        return (
            risk if sensitive else 0,
            flight.departure.date(),
            risk,
            flight.departure,
            flight.flight_no,
        )

    return key


def _option(flight: Flight, groups: list[int], kind: str) -> dict[str, Any]:
    return {
        "type": kind,
        "flights": [
            {
                "flight_no": flight.flight_no,
                "departure_datetime": flight.departure_datetime,
                "seats_assigned": sum(groups),
            }
        ],
        "group_sizes": groups,
        "base_fare_usd": flight.base_fare_usd,
        "weather_risk": flight.weather_risk_flag,
    }


def _dedupe(codes: list[str]) -> list[str]:
    return list(dict.fromkeys(codes))


def _onward_connection_reason(booking: Booking, flights_by_no: dict[str, Flight]) -> str | None:
    """Connections are never re-planned (spec R-14). A full onward flight still counts as operating."""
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
) -> BookingResult:
    """Filters are never relaxed: no qualifying flight means manual review."""
    lap_infant = lap_infant_confirmed and booking.travels_with_infant and booking.party_size > 1
    seats_needed = booking.party_size - 1 if lap_infant else booking.party_size
    reason_codes: list[str] = []
    excluded: list[dict[str, str]] = []

    def result(status: str, options: list[dict[str, Any]]) -> BookingResult:
        ranked = [] if status == "manual_review" else [
            {"rank": i + 1, **o} for i, o in enumerate(options[:MAX_OPTIONS])
        ]
        return BookingResult(
            booking_id=booking.booking_id,
            status=status,
            party_size=booking.party_size,
            seats_needed=seats_needed,
            options=ranked,
            needs_agent_confirmation=status == "agent_review",
            reason_codes=_dedupe(reason_codes),
            excluded_flights=sorted(excluded, key=lambda e: (e["flight_no"] or "", e["reason"])),
        )

    if booking.waiver_eligible is None:
        reason_codes.append(R.WAIVER_ELIGIBLE_MISSING)
        return result("manual_review", [])

    if booking.travels_with_infant:
        reason_codes.append(R.LAP_INFANT_CONFIRMED if lap_infant else R.INFANT_SEAT_UNCONFIRMED)

    for row in quarantined:
        if same_route(row.origin_airport, row.destination_airport, booking):
            excluded.append({"flight_no": row.flight_no, "reason": R.MALFORMED_ROW})

    eligible: list[Flight] = []
    for flight in flights:
        if not same_route(flight.origin_airport, flight.destination_airport, booking):
            continue
        reason = booking_exclusion(flight, booking, policy, seats_needed)
        if reason:
            excluded.append({"flight_no": flight.flight_no, "reason": reason})
        else:
            eligible.append(flight)
    eligible.sort(key=rank_key(booking))

    pairs = companion_pairs(booking, seats_needed, lap_infant)
    options: list[dict[str, Any]] = []
    if not must_sit_together(booking):
        # Adjacent seats are not required, so a qualifying flight is a together
        # option; group_sizes still shows the known seat blocks. A wheelchair
        # passenger's companion must still fit in the adjacent block.
        for flight in eligible:
            groups = partition_party(seats_needed, flight.open_seats_adjacent_max, pairs)
            if groups is None:
                excluded.append({"flight_no": flight.flight_no, "reason": R.NO_LEGAL_SPLIT})
            else:
                options.append(_option(flight, groups, "together"))
    else:
        together = [f for f in eligible if f.open_seats_adjacent_max >= seats_needed]
        if together:
            options = [_option(f, [seats_needed], "together") for f in together]
        else:
            reason_codes.append(R.NO_ADJACENT_BLOCK_FOR_PARTY)
            for flight in eligible:
                groups = partition_party(seats_needed, flight.open_seats_adjacent_max, pairs)
                if groups is None:
                    excluded.append({"flight_no": flight.flight_no, "reason": R.NO_LEGAL_SPLIT})
                else:
                    options.append(_option(flight, groups, "split"))
            # Fewest groups first (3+1 beats 2+1+1); `eligible` order breaks ties, so earliest wins.
            options.sort(key=lambda o: len(o["group_sizes"]))
            if options and booking.waiver_eligible is False:
                # Spec R-26 / OQ-02: not-covered bookings are not split by default.
                reason_codes.append(R.SPLIT_NOT_COVERED)
                options = []

    if not options:
        reason_codes.append(R.NO_VALID_FLIGHT)
        return result("manual_review", [])

    flights_by_no = {f.flight_no: f for f in flights}
    onward = _onward_connection_reason(booking, flights_by_no)
    if onward:
        reason_codes.append(onward)
    if not note_is_understood(booking.agent_note):
        reason_codes.append(R.AGENT_NOTE_UNREVIEWED)

    needs_agent = (
        any(o["type"] == "split" for o in options)
        or (booking.travels_with_infant and not lap_infant)
        or onward is not None
        or R.AGENT_NOTE_UNREVIEWED in reason_codes
    )
    return result("agent_review" if needs_agent else "offered", options)
