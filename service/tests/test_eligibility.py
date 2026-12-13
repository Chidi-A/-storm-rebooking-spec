from datetime import date

import pytest

from conftest import booking, exclusions, flight, offered_flights, result, run
from rebooking.loading import load_policy


@pytest.mark.parametrize("status", ["cancelled", " Cancelled ", "CANCELLED"])
def test_cancelled_flight_is_excluded_after_normalizing(status):
    outcome = run([booking()], [flight("WN1", status=status), flight("WN2", departure="2026-11-20T10:00")])
    res = result(outcome)
    assert exclusions(res)["WN1"] == "cancelled"
    assert offered_flights(res) == ["WN2"]
    assert {"booking_id": None, "flight_no": "WN1", "reason": "cancelled", "raw_row": None} in outcome.audit


def test_full_flight_is_excluded_as_no_capacity():
    outcome = run([booking()], [flight("WN1", seats=0, adjacent=0), flight("WN2", departure="2026-11-20T10:00")])
    res = result(outcome)
    assert exclusions(res)["WN1"] == "no_capacity"
    assert offered_flights(res) == ["WN2"]
    assert outcome.summary["flight_file_exclusions"] == {"no_capacity": 1}


def test_full_onward_flight_is_still_operating():
    full_onward = flight("WN9", origin="HOU", destination="MCO", seats=0, adjacent=0)
    res = result(run([booking(onward="WN9")], [flight("WN1"), full_onward]))
    assert "onward_connection_cancelled" not in res["reason_codes"]
    assert "onward_connection_unverified" in res["reason_codes"]


def test_onward_connection_is_a_flag_and_same_route_options_are_still_offered():
    cancelled_onward = flight("WN9", origin="HOU", destination="MCO", status="cancelled")
    res = result(run([booking(onward="WN9")], [flight("WN1"), cancelled_onward]))
    assert "onward_connection_cancelled" in res["reason_codes"]
    assert offered_flights(res) == ["WN1"]
    assert res["status"] == "offered"


def test_call_after_waiver_end_routes_to_rm_with_no_options():
    res = result(run([booking()], [flight()], call_date=date(2026, 11, 24)))
    assert res["status"] == "manual_review"
    assert res["options"] == []
    assert res["reason_codes"] == ["waiver_expired"]


def test_call_on_last_waiver_day_is_still_served():
    outcome = run([booking()], [flight()], call_date=date(2026, 11, 23))
    assert result(outcome)["status"] == "offered"
    assert outcome.summary["waiver_expiry_checked"] is True


def test_without_a_call_date_r01_is_not_checked():
    outcome = run([booking()], [flight()])
    assert outcome.summary["waiver_expiry_checked"] is False


def test_short_row_is_quarantined_with_raw_line_and_never_offered():
    outcome = run([booking(origin="LAS", destination="DEN")], ["WN1154,LAS,DEN,2026", flight("WN2", origin="LAS", destination="DEN")])
    assert outcome.summary["quarantined_seat_rows"] == [
        {"flight_no": "WN1154", "line_number": 2, "raw_line": "WN1154,LAS,DEN,2026"}
    ]
    res = result(outcome)
    assert exclusions(res)["WN1154"] == "malformed_row"
    assert offered_flights(res) == ["WN2"]
    assert {"booking_id": None, "flight_no": "WN1154", "reason": "malformed_row", "raw_row": "WN1154,LAS,DEN,2026"} in outcome.audit


@pytest.mark.parametrize(
    "bad",
    [
        flight("WNX", departure="2026-11-19T25:00"),
        flight("WNX", departure="2026-02-30T10:00"),
        flight("WNX", departure="tomorrow"),
        flight("WNX", seats=""),
        flight("WNX", adjacent=""),
        flight("WNX", status=""),
        flight("WNX", weather=""),
        flight("WNX", seats=2, adjacent=5),
    ],
)
def test_unparseable_values_are_quarantined_not_defaulted(bad):
    outcome = run([booking()], [bad])
    assert [q["raw_line"] for q in outcome.summary["quarantined_seat_rows"]] == [bad]
    res = result(outcome)
    assert res["options"] == []
    assert exclusions(res)["WNX"] == "malformed_row"


def test_earliest_departure_is_a_hard_floor():
    flights = [
        flight("WN_EARLY", departure="2026-11-19T10:29"),
        flight("WN_EXACT", departure="2026-11-19T10:30"),
        flight("WN_LATER", departure="2026-11-19T15:00"),
    ]
    res = result(run([booking(earliest="2026-11-19T10:30:00")], flights))
    assert exclusions(res)["WN_EARLY"] == "before_earliest_acceptable"
    assert offered_flights(res) == ["WN_EXACT", "WN_LATER"]


def test_floor_never_relaxed_when_only_earlier_flights_have_seats():
    res = result(run([booking(earliest="2026-11-21T12:00:00")], [flight("WN1", departure="2026-11-21T11:59")]))
    assert res["status"] == "manual_review"
    assert res["options"] == []
    assert exclusions(res) == {"WN1": "before_earliest_acceptable"}


def test_qualifying_flights_rank_by_earliest_departure():
    flights = [flight("WN3", departure="2026-11-21T08:00"), flight("WN1", departure="2026-11-19T08:00"), flight("WN2", departure="2026-11-20T08:00")]
    assert offered_flights(result(run([booking()], flights))) == ["WN1", "WN2"]


def test_travel_window_and_status_come_from_policy():
    flights = [flight("WN_OUT", departure="2026-11-24T08:00"), flight("WN_ODD", status="diverted"), flight("WN_OK", status="Delayed")]
    res = result(run([booking()], flights))
    assert exclusions(res) == {"WN_OUT": "outside_travel_window", "WN_ODD": "unusable_status"}
    assert offered_flights(res) == ["WN_OK"]


def test_every_booking_exclusion_is_in_the_audit():
    outcome = run([booking()], [flight("WN1", seats=0, adjacent=0), flight("WN2", departure="2026-11-17T08:00"), flight("WN3", seats=1, adjacent=1)])
    res = result(outcome)
    for entry in res["excluded_flights"]:
        assert {"booking_id": "BKG-1", "flight_no": entry["flight_no"], "reason": entry["reason"], "raw_row": None} in outcome.audit


def test_malformed_booking_row_still_gets_an_object():
    outcome = run([booking("BKG-1"), booking("BKG-2", earliest="not-a-date")], [flight()])
    assert [r.booking_id for r in outcome.bookings] == ["BKG-1", "BKG-2"]
    res = result(outcome, "BKG-2")
    assert res["status"] == "manual_review"
    assert res["reason_codes"] == ["malformed_row"]


def test_policy_missing_key_raises_instead_of_defaulting():
    with pytest.raises(ValueError):
        load_policy("policy_id: X\ntravel_window:\n  from: 2026-11-18\n")


def test_policy_reads_waiver_end_date():
    policy = load_policy(
        "policy_id: X\nwaiver: {in_force_through: 2026-11-23}\n"
        "travel_window: {from: 2026-11-18, to: 2026-11-23}\nflight_rules: {usable_flight_status: [scheduled]}\n"
    )
    assert policy.waiver_in_force_through == date(2026, 11, 23)
