"""FastAPI app. The service suggests; agents commit bookings elsewhere."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query

from . import service
from .auth import get_settings, require_agent
from .config import Settings
from .output import run_rebooking

app = FastAPI(title="Storm rebooking service", version="0.2.0")

CALL_DATE = Query(None, description="Date of the call. Drives R-01 (waiver expired); not checked when omitted.")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/runs")
def create_run(
    call_date: date | None = CALL_DATE,
    settings: Settings = Depends(get_settings),
    _agent: dict[str, Any] = Depends(require_agent),
) -> dict[str, Any]:
    """Rebooking suggestions for every cancelled booking, plus the run summary."""
    return service.run(settings, call_date=call_date)


@app.get("/bookings/{booking_id}/options")
def booking_options(
    booking_id: str,
    lap_infant_confirmed: bool = Query(False, description="Agent confirmed the infant travels on a lap (R-28)"),
    call_date: date | None = CALL_DATE,
    settings: Settings = Depends(get_settings),
    _agent: dict[str, Any] = Depends(require_agent),
) -> dict[str, Any]:
    """One booking's options. Re-run with lap_infant_confirmed=true after the agent asks the customer."""
    policy = service.load_policy_from_settings(settings)
    bookings_table, flights_table = service.load_tables(settings)
    confirmed = frozenset({booking_id}) if lap_infant_confirmed else frozenset()
    outcome = run_rebooking(bookings_table, flights_table, policy, confirmed, call_date)
    for result in outcome.bookings:
        if result.booking_id == booking_id:
            return result.to_dict()
    raise HTTPException(404, f"booking {booking_id} not found")
