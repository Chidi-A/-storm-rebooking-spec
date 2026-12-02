"""Supabase access over PostgREST with the service-role key. Server-side only."""

from __future__ import annotations

from typing import Any

import httpx

from .loading import BOOKING_COLUMNS, FLIGHT_COLUMNS, ParsedTable, parse_local_datetime, table_from_rows, to_booking, to_flight

PAGE_SIZE = 1000


class SupabaseStore:
    def __init__(self, url: str, service_role_key: str, client: httpx.Client | None = None):
        self._base = url.rstrip("/") + "/rest/v1"
        self._client = client or httpx.Client(timeout=30)
        self._headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
        }

    def _select_all(self, table: str, columns: list[str]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        start = 0
        while True:
            response = self._client.get(
                f"{self._base}/{table}",
                params={"select": ",".join(columns)},
                headers={**self._headers, "Range-Unit": "items", "Range": f"{start}-{start + PAGE_SIZE - 1}"},
            )
            response.raise_for_status()
            page = response.json()
            rows.extend(page)
            if len(page) < PAGE_SIZE:
                return rows
            start += PAGE_SIZE

    def _insert(self, table: str, rows: list[dict[str, Any]], upsert: bool = False, returning: bool = False) -> list[dict[str, Any]]:
        if not rows:
            return []
        prefer = ["return=representation" if returning else "return=minimal"]
        if upsert:
            prefer.append("resolution=merge-duplicates")
        response = self._client.post(
            f"{self._base}/{table}", json=rows, headers={**self._headers, "Prefer": ",".join(prefer)}
        )
        response.raise_for_status()
        return response.json() if returning else []

    def load_tables(self) -> tuple[ParsedTable, ParsedTable]:
        bookings = table_from_rows(self._select_all("cancelled_bookings", BOOKING_COLUMNS), BOOKING_COLUMNS)
        flights = table_from_rows(self._select_all("flight_availability", FLIGHT_COLUMNS), FLIGHT_COLUMNS)
        return bookings, flights

    def ingest(self, bookings: ParsedTable, flights: ParsedTable) -> dict[str, int]:
        """Loads parsed CSV rows. Rows that fail parsing go to quarantined_rows, never into the source tables."""
        booking_rows, flight_rows, quarantined = [], [], []
        for line in bookings.malformed:
            quarantined.append({"source": "cancelled_bookings", "key": (line.cells[0] if line.cells else "").strip() or None, "line_number": line.line_number, "raw_line": line.raw_line})
        for record in bookings.records:
            if to_booking(record) is None:
                quarantined.append({"source": "cancelled_bookings", "key": record.values.get("booking_id") or None, "line_number": record.line_number, "raw_line": record.raw_line})
            else:
                booking_rows.append(_booking_row(record.values))
        for line in flights.malformed:
            quarantined.append({"source": "flight_availability", "key": (line.cells[0] if line.cells else "").strip() or None, "line_number": line.line_number, "raw_line": line.raw_line})
        for record in flights.records:
            if to_flight(record) is None:
                quarantined.append({"source": "flight_availability", "key": record.values.get("flight_no") or None, "line_number": record.line_number, "raw_line": record.raw_line})
            else:
                flight_rows.append(_flight_row(record.values))
        self._insert("cancelled_bookings", booking_rows, upsert=True)
        self._insert("flight_availability", flight_rows, upsert=True)
        self._insert("quarantined_rows", quarantined)
        return {"bookings": len(booking_rows), "flights": len(flight_rows), "quarantined": len(quarantined)}

    def save_run(self, policy_id: str, summary: dict[str, Any], audit: list[dict[str, Any]], results: list[dict[str, Any]], quarantined: list[dict[str, Any]], messages: list[dict[str, Any]]) -> str:
        run = self._insert("rebooking_runs", [{"policy_id": policy_id, "summary": summary}], returning=True)[0]
        run_id = run["id"]
        self._insert("exclusion_audit", [{**a, "run_id": run_id} for a in audit])
        self._insert("quarantined_rows", [{**q, "run_id": run_id} for q in quarantined])
        self._insert("rebooking_results", [{"run_id": run_id, "booking_id": r["booking_id"], "status": r["status"], "result": r} for r in results])
        self._insert("drafted_messages", [{**m, "run_id": run_id} for m in messages])
        return run_id


def _blank_to_none(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _bool_or_none(value: str | None) -> bool | None:
    text = (value or "").strip().lower()
    return True if text == "true" else False if text == "false" else None


def _ts(value: str | None) -> str | None:
    parsed = parse_local_datetime(value)
    return parsed.isoformat() if parsed else None


def _booking_row(v: dict[str, str]) -> dict[str, Any]:
    return {
        "booking_id": v["booking_id"].strip(),
        "party_size": int(v["party_size"]),
        "lead_passenger_name": _blank_to_none(v.get("lead_passenger_name")),
        "cancelled_flight_no": _blank_to_none(v.get("cancelled_flight_no")),
        "origin_airport": v["origin_airport"].strip().upper(),
        "destination_airport": v["destination_airport"].strip().upper(),
        "scheduled_departure": _ts(v.get("scheduled_departure")),
        "cancellation_time": _ts(v.get("cancellation_time")),
        "fare_class": _blank_to_none(v.get("fare_class")),
        "fare_paid_usd": _blank_to_none(v.get("fare_paid_usd")),
        "waiver_eligible": _bool_or_none(v.get("waiver_eligible")),
        "onward_connection_flight_no": _blank_to_none(v.get("onward_connection_flight_no")),
        "has_checked_bags": _bool_or_none(v.get("has_checked_bags")),
        "needs_wheelchair_assist": _bool_or_none(v["needs_wheelchair_assist"]),
        "travels_with_infant": _bool_or_none(v["travels_with_infant"]),
        "loyalty_tier": _blank_to_none(v.get("loyalty_tier")),
        "hotel_voucher_issued": _bool_or_none(v.get("hotel_voucher_issued")),
        "earliest_acceptable_departure": _ts(v["earliest_acceptable_departure"]),
        "agent_note": _blank_to_none(v.get("agent_note")),
    }


def _flight_row(v: dict[str, str]) -> dict[str, Any]:
    return {
        "flight_no": v["flight_no"].strip(),
        "origin_airport": v["origin_airport"].strip().upper(),
        "destination_airport": v["destination_airport"].strip().upper(),
        "departure_datetime": _ts(v["departure_datetime"]),
        "arrival_datetime": _ts(v["arrival_datetime"]),
        "aircraft_type": _blank_to_none(v.get("aircraft_type")),
        "open_seats_total": int(v["open_seats_total"]),
        "open_seats_adjacent_max": int(v["open_seats_adjacent_max"]),
        "fare_class_open": _blank_to_none(v.get("fare_class_open")),
        "base_fare_usd": v["base_fare_usd"].strip(),
        "flight_status": v["flight_status"].strip().lower(),
        "weather_risk_flag": _bool_or_none(v["weather_risk_flag"]),
    }


def lead_names_from_table(table: ParsedTable) -> dict[str, str]:
    return {
        (r.values.get("booking_id") or "").strip(): (r.values.get("lead_passenger_name") or "").strip()
        for r in table.records
    }
