"""CSV and policy loading. Rows that fail to parse are returned, never repaired."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import yaml

FLIGHT_COLUMNS = [
    "flight_no",
    "origin_airport",
    "destination_airport",
    "departure_datetime",
    "arrival_datetime",
    "aircraft_type",
    "open_seats_total",
    "open_seats_adjacent_max",
    "fare_class_open",
    "base_fare_usd",
    "flight_status",
    "weather_risk_flag",
]

BOOKING_COLUMNS = [
    "booking_id",
    "party_size",
    "lead_passenger_name",
    "cancelled_flight_no",
    "origin_airport",
    "destination_airport",
    "scheduled_departure",
    "cancellation_time",
    "fare_class",
    "fare_paid_usd",
    "waiver_eligible",
    "onward_connection_flight_no",
    "has_checked_bags",
    "needs_wheelchair_assist",
    "travels_with_infant",
    "loyalty_tier",
    "hotel_voucher_issued",
    "earliest_acceptable_departure",
    "agent_note",
]

_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?$")


@dataclass(frozen=True)
class RawRecord:
    line_number: int | None
    raw_line: str
    values: dict[str, str]


@dataclass(frozen=True)
class MalformedLine:
    line_number: int | None
    raw_line: str
    cells: list[str]


@dataclass
class ParsedTable:
    records: list[RawRecord] = field(default_factory=list)
    malformed: list[MalformedLine] = field(default_factory=list)


@dataclass(frozen=True)
class Flight:
    flight_no: str
    origin_airport: str
    destination_airport: str
    departure_datetime: str
    departure: datetime
    arrival: datetime
    open_seats_total: int
    open_seats_adjacent_max: int
    fare_class_open: str
    base_fare_usd: float
    flight_status: str
    weather_risk_flag: bool
    raw_line: str
    line_number: int | None


@dataclass(frozen=True)
class Booking:
    booking_id: str
    party_size: int
    lead_passenger_name: str
    origin_airport: str
    destination_airport: str
    fare_class: str
    fare_paid_usd: float | None
    waiver_eligible: bool | None
    onward_connection_flight_no: str
    needs_wheelchair_assist: bool
    travels_with_infant: bool
    earliest_acceptable_departure: datetime
    agent_note: str


@dataclass(frozen=True)
class Policy:
    policy_id: str
    waiver_in_force_through: date
    travel_window_from: date
    travel_window_to: date
    usable_flight_status: tuple[str, ...]


def parse_local_datetime(value: Any) -> datetime | None:
    """Origin-airport wall-clock time. The files carry no offsets, so none is added."""
    text = _text(value)
    if not _DATETIME.match(text):
        return None
    try:
        return datetime.fromisoformat(text.replace(" ", "T"))
    except ValueError:
        return None


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _bool(value: Any) -> bool | None:
    text = _text(value).lower()
    if text == "true":
        return True
    if text == "false":
        return False
    return None


def _count(value: Any) -> int | None:
    text = _text(value)
    return int(text) if re.fullmatch(r"\d+", text) else None


def _money(value: Any) -> float | None:
    text = _text(value)
    return float(text) if re.fullmatch(r"\d+(\.\d+)?", text) else None


def _split_line(line: str) -> list[str] | None:
    try:
        return next(csv.reader([line], strict=True))
    except (csv.Error, StopIteration):
        return None


def parse_csv(content: str, required_columns: list[str]) -> ParsedTable:
    """One physical line per row. Rows whose field count differs from the header are malformed."""
    lines = content.lstrip("\ufeff").splitlines()
    while lines and lines[-1] == "":
        lines.pop()
    header = _split_line(lines[0]) if lines else None
    missing = [c for c in required_columns if not header or c not in header]
    if missing:
        raise ValueError(f"CSV header is missing columns: {', '.join(missing)}")

    table = ParsedTable()
    for index, raw in enumerate(lines[1:], start=2):
        cells = _split_line(raw)
        if cells is None or len(cells) != len(header):
            table.malformed.append(MalformedLine(index, raw, cells if cells is not None else raw.split(",")))
            continue
        table.records.append(RawRecord(index, raw, dict(zip(header, cells))))
    return table


def to_flight(record: RawRecord) -> Flight | None:
    """A typed flight, or None when any field the service reads is blank or unparseable."""
    v = record.values
    departure = parse_local_datetime(v.get("departure_datetime"))
    arrival = parse_local_datetime(v.get("arrival_datetime"))
    seats = _count(v.get("open_seats_total"))
    adjacent = _count(v.get("open_seats_adjacent_max"))
    fare = _money(v.get("base_fare_usd"))
    weather = _bool(v.get("weather_risk_flag"))
    status = _text(v.get("flight_status")).lower()
    flight_no = _text(v.get("flight_no"))
    origin = _text(v.get("origin_airport")).upper()
    destination = _text(v.get("destination_airport")).upper()
    if (
        not flight_no
        or not origin
        or not destination
        or departure is None
        or arrival is None
        or seats is None
        or adjacent is None
        or adjacent > seats
        or fare is None
        or weather is None
        or not status
    ):
        return None
    return Flight(
        flight_no=flight_no,
        origin_airport=origin,
        destination_airport=destination,
        departure_datetime=_text(v.get("departure_datetime")),
        departure=departure,
        arrival=arrival,
        open_seats_total=seats,
        open_seats_adjacent_max=adjacent,
        fare_class_open=_text(v.get("fare_class_open")),
        base_fare_usd=fare,
        flight_status=status,
        weather_risk_flag=weather,
        raw_line=record.raw_line,
        line_number=record.line_number,
    )


def to_booking(record: RawRecord) -> Booking | None:
    """A typed booking, or None when a field the service reads is unparseable.

    A blank `waiver_eligible` stays None: that is a routing case (spec R-05), not a malformed row.
    A blank `fare_paid_usd` stays None and blocks any computed fare difference.
    """
    v = record.values
    waiver_text = _text(v.get("waiver_eligible"))
    waiver = None if waiver_text == "" else _bool(waiver_text)
    fare_paid_text = _text(v.get("fare_paid_usd"))
    fare_paid = None if fare_paid_text == "" else _money(fare_paid_text)
    party_size = _count(v.get("party_size"))
    earliest = parse_local_datetime(v.get("earliest_acceptable_departure"))
    wheelchair = _bool(v.get("needs_wheelchair_assist"))
    infant = _bool(v.get("travels_with_infant"))
    booking_id = _text(v.get("booking_id"))
    origin = _text(v.get("origin_airport")).upper()
    destination = _text(v.get("destination_airport")).upper()
    if (
        not booking_id
        or party_size is None
        or party_size < 1
        or not origin
        or not destination
        or (waiver_text != "" and waiver is None)
        or (fare_paid_text != "" and fare_paid is None)
        or wheelchair is None
        or infant is None
        or earliest is None
    ):
        return None
    return Booking(
        booking_id=booking_id,
        party_size=party_size,
        lead_passenger_name=_text(v.get("lead_passenger_name")),
        origin_airport=origin,
        destination_airport=destination,
        fare_class=_text(v.get("fare_class")),
        fare_paid_usd=fare_paid,
        waiver_eligible=waiver,
        onward_connection_flight_no=_text(v.get("onward_connection_flight_no")),
        needs_wheelchair_assist=wheelchair,
        travels_with_infant=infant,
        earliest_acceptable_departure=earliest,
        agent_note=_text(v.get("agent_note")),
    )


def load_policy(content: str) -> Policy:
    """Reads only the keys the service uses. Missing keys raise instead of defaulting."""
    data = yaml.safe_load(content) or {}
    try:
        window = data["travel_window"]
        start, end = window["from"], window["to"]
        statuses = data["flight_rules"]["usable_flight_status"]
        policy_id = data["policy_id"]
        in_force_through = data["waiver"]["in_force_through"]
    except (KeyError, TypeError) as error:
        raise ValueError(f"policy file is missing {error}") from error
    if not all(isinstance(d, date) for d in (start, end, in_force_through)) or not statuses:
        raise ValueError("policy dates or usable_flight_status are invalid")
    return Policy(
        policy_id=str(policy_id),
        waiver_in_force_through=in_force_through,
        travel_window_from=start,
        travel_window_to=end,
        usable_flight_status=tuple(str(s).strip().lower() for s in statuses),
    )


def table_from_rows(rows: list[dict[str, Any]], columns: list[str]) -> ParsedTable:
    """Same shape as `parse_csv`, built from Supabase rows. Values go through the same parsers."""
    table = ParsedTable()
    for row in rows:
        values = {}
        for column in columns:
            value = row.get(column)
            if isinstance(value, bool):
                values[column] = "true" if value else "false"
            elif value is None:
                values[column] = ""
            else:
                values[column] = str(value)
        raw = ",".join(values[c] for c in columns)
        table.records.append(RawRecord(None, raw, values))
    return table
