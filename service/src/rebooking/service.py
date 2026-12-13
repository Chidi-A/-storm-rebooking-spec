"""Wires loading, matching, drafting and persistence together for the API and CLI."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from .config import Settings
from .loading import BOOKING_COLUMNS, FLIGHT_COLUMNS, ParsedTable, Policy, load_policy, parse_csv
from .messages import draft_message, openrouter_sender
from .output import RunOutcome, run_rebooking
from .store import SupabaseStore, lead_names_from_table


def load_policy_from_settings(settings: Settings) -> Policy:
    settings.require("policy_path")
    return load_policy(Path(settings.policy_path).read_text(encoding="utf-8"))


def store_from_settings(settings: Settings) -> SupabaseStore:
    settings.require("supabase_url", "supabase_service_role_key")
    return SupabaseStore(settings.supabase_url, settings.supabase_service_role_key)


def load_csv_tables(settings: Settings) -> tuple[ParsedTable, ParsedTable]:
    settings.require("cancelled_bookings_csv", "flight_availability_csv")
    bookings = parse_csv(Path(settings.cancelled_bookings_csv).read_text(encoding="utf-8"), BOOKING_COLUMNS)
    flights = parse_csv(Path(settings.flight_availability_csv).read_text(encoding="utf-8"), FLIGHT_COLUMNS)
    return bookings, flights


def load_tables(settings: Settings) -> tuple[ParsedTable, ParsedTable]:
    if settings.data_source == "supabase":
        return store_from_settings(settings).load_tables()
    return load_csv_tables(settings)


def run(
    settings: Settings,
    lap_infant_confirmed: frozenset[str] = frozenset(),
    call_date: date | None = None,
) -> dict[str, Any]:
    policy = load_policy_from_settings(settings)
    bookings_table, flights_table = load_tables(settings)
    outcome: RunOutcome = run_rebooking(bookings_table, flights_table, policy, lap_infant_confirmed, call_date)
    results = [r.to_dict() for r in outcome.bookings]

    messages: list[dict[str, Any]] = []
    if settings.draft_messages:
        names = lead_names_from_table(bookings_table)
        send = openrouter_sender(settings.openrouter_api_key) if settings.openrouter_api_key else None
        for result in results:
            messages.append(
                draft_message(
                    result,
                    names.get(result["booking_id"]),
                    settings.openrouter_model,
                    send,
                    timeout_seconds=settings.openrouter_timeout_seconds,
                    retries=settings.openrouter_retries,
                ).to_row()
            )

    run_id = None
    if settings.persist:
        run_id = store_from_settings(settings).save_run(
            policy.policy_id, outcome.summary, outcome.audit, results, outcome.quarantined_rows, messages
        )
    return {"run_id": run_id, "bookings": results, "summary": outcome.summary}
