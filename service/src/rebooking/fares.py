"""Fare treatment (spec 5.3). Computed from the record and the flight, never asked."""

from __future__ import annotations

from typing import Any

from . import reasons as R
from .loading import Booking, Flight

ELIGIBLE = "eligible_no_difference"
COLLECT = "collect"
NO_DIFFERENCE = "no_difference"
LOWER_CONFIRM_WITH_LEAD = "lower_fare_confirm_with_lead"
CLASS_MISMATCH = "class_mismatch_no_amount"
FARE_PAID_MISSING = "fare_paid_missing"

REASON_FOR_TREATMENT = {
    COLLECT: R.FARE_COLLECT_REQUIRED,
    LOWER_CONFIRM_WITH_LEAD: R.FARE_LOWER_CONFIRM_WITH_LEAD,
    CLASS_MISMATCH: R.FARE_CLASS_MISMATCH,
    FARE_PAID_MISSING: R.FARE_PAID_MISSING,
}

MESSAGES = {
    ELIGIBLE: "No fare difference. No change fee. Original fare carries over.",
    NO_DIFFERENCE: "No fare difference.",
    LOWER_CONFIRM_WITH_LEAD: "Lower fare: refund handling per standard fare rules — confirm with lead.",
    FARE_PAID_MISSING: "Fare paid is blank on the booking; no difference can be computed.",
}


def fare_effect(booking: Booking, flights: list[Flight], seats_needed: int) -> dict[str, Any]:
    """One result per option. Not-covered bookings only reach here with a single flight (R-26)."""
    open_classes = [f.fare_class_open for f in flights]
    class_differs = any(c != booking.fare_class for c in open_classes)
    effect: dict[str, Any] = {
        "fare_class": booking.fare_class,
        "fare_class_open": open_classes[0] if len(open_classes) == 1 else open_classes,
        "class_differs": class_differs,
        "difference_usd": None,
    }

    if booking.waiver_eligible:
        # R-19, R-19a: settled result; a class difference is allowed and shown.
        return {**effect, "treatment": ELIGIBLE, "difference_usd": 0.0, "message": MESSAGES[ELIGIBLE]}

    flight = flights[0]
    if class_differs or not booking.fare_class:
        # R-17a: the extract has no price for the original class on this flight.
        message = (
            f"Open fare is for {flight.fare_class_open}; original-class price is not in the extract."
        )
        return {**effect, "treatment": CLASS_MISMATCH, "message": message}
    if booking.fare_paid_usd is None:
        return {**effect, "treatment": FARE_PAID_MISSING, "message": MESSAGES[FARE_PAID_MISSING]}

    # R-17: base_fare_usd is one seat; fare_paid_usd is the booking total.
    difference = round(flight.base_fare_usd * seats_needed - booking.fare_paid_usd, 2)
    if difference > 0:
        return {**effect, "treatment": COLLECT, "difference_usd": difference, "message": f"Collect ${difference:.2f}."}
    if difference < 0:
        return {**effect, "treatment": LOWER_CONFIRM_WITH_LEAD, "difference_usd": difference, "message": MESSAGES[LOWER_CONFIRM_WITH_LEAD]}
    return {**effect, "treatment": NO_DIFFERENCE, "difference_usd": 0.0, "message": MESSAGES[NO_DIFFERENCE]}


def needs_agent(effect: dict[str, Any]) -> bool:
    return effect["treatment"] in REASON_FOR_TREATMENT
