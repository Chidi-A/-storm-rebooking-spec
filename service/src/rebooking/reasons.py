"""Reason codes shared by the audit table and the per-booking output."""

# Flight exclusions
CANCELLED = "cancelled"
NO_CAPACITY = "no_capacity"
MALFORMED_ROW = "malformed_row"
UNUSABLE_STATUS = "unusable_status"
OUTSIDE_TRAVEL_WINDOW = "outside_travel_window"
BEFORE_EARLIEST_ACCEPTABLE = "before_earliest_acceptable"
INSUFFICIENT_PARTY_CAPACITY = "insufficient_party_capacity"

# Routing (spec 5.1, R-23a, R-26)
WAIVER_EXPIRED = "waiver_expired"
WAIVER_ELIGIBLE_MISSING = "waiver_eligible_missing"
NO_VALID_FLIGHT = "no_valid_flight"
SPLIT_NOT_COVERED = "split_not_covered"

# Seating (spec 5.4, 5.5)
NO_ADJACENT_BLOCK_FOR_PARTY = "no_adjacent_block_for_party"
SPLIT_CONSENT_REQUIRED = "split_consent_required"
INFANT_SEAT_UNCONFIRMED = "infant_seat_unconfirmed"
LAP_INFANT_CONFIRMED = "lap_infant_confirmed"

# Fare treatment (spec 5.3)
FARE_COLLECT_REQUIRED = "fare_collect_required"
FARE_LOWER_CONFIRM_WITH_LEAD = "fare_lower_confirm_with_lead"
FARE_CLASS_MISMATCH = "fare_class_mismatch"
FARE_PAID_MISSING = "fare_paid_missing"

# Shown to the agent; never change status (spec R-14)
ONWARD_CONNECTION_UNVERIFIED = "onward_connection_unverified"
ONWARD_CONNECTION_CANCELLED = "onward_connection_cancelled"
