"""Reason codes shared by the audit table and the per-booking output."""

# Flight exclusions
CANCELLED = "cancelled"
NO_CAPACITY = "no_capacity"
MALFORMED_ROW = "malformed_row"
UNUSABLE_STATUS = "unusable_status"
OUTSIDE_TRAVEL_WINDOW = "outside_travel_window"
BEFORE_EARLIEST_ACCEPTABLE = "before_earliest_acceptable"
INSUFFICIENT_PARTY_CAPACITY = "insufficient_party_capacity"
NO_LEGAL_SPLIT = "no_legal_split"

# Seating and routing
NO_ADJACENT_BLOCK_FOR_PARTY = "no_adjacent_block_for_party"
INFANT_SEAT_UNCONFIRMED = "infant_seat_unconfirmed"
LAP_INFANT_CONFIRMED = "lap_infant_confirmed"
SPLIT_NOT_COVERED = "split_not_covered"
WAIVER_ELIGIBLE_MISSING = "waiver_eligible_missing"
NO_VALID_FLIGHT = "no_valid_flight"
AGENT_NOTE_UNREVIEWED = "agent_note_unreviewed"
ONWARD_CONNECTION_UNVERIFIED = "onward_connection_unverified"
ONWARD_CONNECTION_CANCELLED = "onward_connection_cancelled"
