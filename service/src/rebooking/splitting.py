"""Cross-flight party splits (spec R-22, R-24)."""

from __future__ import annotations

from datetime import datetime
from itertools import combinations

from .loading import Flight


def assign_counts(flights: list[Flight], seats_needed: int) -> list[int] | None:
    """Fill the earliest flight first, leaving at least one passenger for each later flight.

    None when the flights cannot carry the party with at least one passenger each.
    """
    counts: list[int] = []
    remaining = seats_needed
    for index, flight in enumerate(flights):
        later = len(flights) - index - 1
        count = min(flight.open_seats_total, remaining - later)
        if count < 1:
            return None
        counts.append(count)
        remaining -= count
    return counts if remaining == 0 else None


def best_split(
    candidates: list[Flight],
    seats_needed: int,
    together_departure: datetime | None,
) -> list[tuple[Flight, int]] | None:
    """Fewest flights, then earliest final arrival.

    Valid (R-24): two or more candidate flights, counts of at least 1 that sum to
    the seats needed, each within that flight's open seats. Shown only when the
    first group departs before the best together option (R-22).
    """
    pool = sorted((f for f in candidates if f.open_seats_total >= 1), key=lambda f: (f.departure, f.flight_no))
    for size in range(2, min(seats_needed, len(pool)) + 1):
        best_key = None
        best: list[tuple[Flight, int]] | None = None
        for combo in combinations(pool, size):
            if together_departure is not None and combo[0].departure >= together_departure:
                continue
            counts = assign_counts(list(combo), seats_needed)
            if counts is None:
                continue
            key = (max(f.arrival for f in combo), combo[0].departure, tuple(f.flight_no for f in combo))
            if best_key is None or key < best_key:
                best_key = key
                best = list(zip(combo, counts))
        if best is not None:
            return best
    return None
