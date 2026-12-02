"""Party seating constraints and same-flight seat groups."""

from __future__ import annotations

import re

from .loading import Booking

_SIT_TOGETHER = re.compile(r"\bsit together\b", re.IGNORECASE)
_HAPPY_TO_SPLIT = re.compile(r"\bhappy to split\b", re.IGNORECASE)


def must_sit_together(booking: Booking) -> bool:
    return booking.travels_with_infant or bool(_SIT_TOGETHER.search(booking.agent_note))


def note_is_understood(note: str) -> bool:
    """Notes the code acts on. Any other note may hold a constraint only an agent can check."""
    return not note or bool(_SIT_TOGETHER.search(note)) or bool(_HAPPY_TO_SPLIT.search(note))


def companion_pairs(booking: Booking, seats_needed: int, lap_infant: bool) -> int:
    """Seated pairs that must stay adjacent: an infant in a seat, a wheelchair passenger.

    A lap infant travels on a companion's lap, so needs no seat pair. Capped by
    the seats in the party, since one companion may cover both.
    """
    pairs = int(booking.travels_with_infant and not lap_infant) + int(booking.needs_wheelchair_assist)
    return min(pairs, seats_needed // 2)


def partition_party(seats_needed: int, adjacent_max: int, pairs: int) -> list[int] | None:
    """Seat groups on one flight, largest adjacent block first.

    The seat file gives only the largest open block, so that block is the one
    group known to be adjacent; everyone else is listed as a single seat.
    Every companion pair must fit inside that block. None means no legal grouping.
    """
    if seats_needed < 1 or adjacent_max < 1:
        return None
    block = min(adjacent_max, seats_needed)
    if block // 2 < pairs:
        return None
    return [block] + [1] * (seats_needed - block)
