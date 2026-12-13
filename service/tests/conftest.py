from __future__ import annotations

from datetime import date

from rebooking.loading import BOOKING_COLUMNS, FLIGHT_COLUMNS, Policy, parse_csv
from rebooking.output import RunOutcome, run_rebooking

POLICY = Policy(
    policy_id="TEST-POLICY",
    waiver_in_force_through=date(2026, 11, 23),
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
    fare_class_open: str = "Wanna Get Away",
) -> str:
    return (
        f"{flight_no},{origin},{destination},{departure},{arrival},737-800,{seats},{adjacent},"
        f"{fare_class_open},{fare},{status},{weather}"
    )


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
    fare_class: str = "Wanna Get Away",
    fare_paid: str = "300.00",
) -> str:
    return (
        f"{booking_id},{party_size},{name},WN3000,{origin},{destination},2026-11-16T08:00:00,"
        f"2026-11-16T05:00:00,{fare_class},{fare_paid},{waiver},{onward},false,{wheelchair},{infant},"
        f"None,false,{earliest},{note}"
    )


def run(
    bookings: list[str],
    flights: list[str],
    lap_infant: frozenset[str] = frozenset(),
    call_date: date | None = None,
) -> RunOutcome:
    return run_rebooking(
        parse_csv("\n".join([BOOKING_HEADER, *bookings]) + "\n", BOOKING_COLUMNS),
        parse_csv("\n".join([FLIGHT_HEADER, *flights]) + "\n", FLIGHT_COLUMNS),
        POLICY,
        lap_infant,
        call_date,
    )


def rules(res: dict) -> list[str]:
    return [o["rule"] for o in res["options"]]


def plan(option: dict) -> list[tuple[str, int]]:
    return [(f["flight_no"], f["seats_assigned"]) for f in option["flights"]]


def result(outcome: RunOutcome, booking_id: str = "BKG-1") -> dict:
    return next(r.to_dict() for r in outcome.bookings if r.booking_id == booking_id)


def offered_flights(res: dict) -> list[str]:
    return [o["flights"][0]["flight_no"] for o in res["options"]]


def exclusions(res: dict) -> dict[str, str]:
    return {e["flight_no"]: e["reason"] for e in res["excluded_flights"]}
