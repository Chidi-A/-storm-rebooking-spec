from __future__ import annotations

from datetime import date

from rebooking.loading import BOOKING_COLUMNS, FLIGHT_COLUMNS, Policy, parse_csv
from rebooking.output import RunOutcome, run_rebooking

POLICY = Policy(
    policy_id="TEST-POLICY",
    travel_window_from=date(2026, 11, 18),
    travel_window_to=date(2026, 11, 23),
    usable_flight_status=("scheduled", "delayed"),
)

FLIGHT_HEADER = ",".join(FLIGHT_COLUMNS)
BOOKING_HEADER = ",".join(BOOKING_COLUMNS)


def flight(
    flight_no: str = "WN1",
    origin: str = "DEN",
    destination: str = "HOU",
    departure: str = "2026-11-19T10:00",
    arrival: str = "2026-11-19T13:00",
    seats: object = 10,
    adjacent: object = 4,
    status: str = "scheduled",
    weather: str = "false",
    fare: str = "150.00",
) -> str:
    return f"{flight_no},{origin},{destination},{departure},{arrival},737-800,{seats},{adjacent},Anytime,{fare},{status},{weather}"


def booking(
    booking_id: str = "BKG-1",
    party_size: int = 2,
    origin: str = "DEN",
    destination: str = "HOU",
    waiver: str = "true",
    onward: str = "",
    wheelchair: str = "false",
    infant: str = "false",
    earliest: str = "2026-11-18T06:00:00",
    note: str = "",
    name: str = "A. Traveller",
) -> str:
    return (
        f"{booking_id},{party_size},{name},WN3000,{origin},{destination},2026-11-16T08:00:00,"
        f"2026-11-16T05:00:00,Wanna Get Away,300.00,{waiver},{onward},false,{wheelchair},{infant},"
        f"None,false,{earliest},{note}"
    )


def run(bookings: list[str], flights: list[str], lap_infant: frozenset[str] = frozenset()) -> RunOutcome:
    return run_rebooking(
        parse_csv("\n".join([BOOKING_HEADER, *bookings]) + "\n", BOOKING_COLUMNS),
        parse_csv("\n".join([FLIGHT_HEADER, *flights]) + "\n", FLIGHT_COLUMNS),
        POLICY,
        lap_infant,
    )


def result(outcome: RunOutcome, booking_id: str = "BKG-1") -> dict:
    return next(r.to_dict() for r in outcome.bookings if r.booking_id == booking_id)


def offered_flights(res: dict) -> list[str]:
    return [o["flights"][0]["flight_no"] for o in res["options"]]


def exclusions(res: dict) -> dict[str, str]:
    return {e["flight_no"]: e["reason"] for e in res["excluded_flights"]}
