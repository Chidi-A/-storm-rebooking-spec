"""Cross-flight splits, spec R-22 to R-27 and tests T-01, T-02, T-06, T-15."""

from conftest import booking, flight, plan, result, rules, run
from rebooking.loading import FLIGHT_COLUMNS, parse_csv
from rebooking.eligibility import prepare_flights
from rebooking.splitting import assign_counts, best_split


def flights_of(*lines):
    parsed = parse_csv("\n".join([",".join(FLIGHT_COLUMNS), *lines]) + "\n", FLIGHT_COLUMNS)
    return prepare_flights(parsed)[0]


def test_assign_counts_fills_the_earliest_flight_first():
    a, b = flights_of(flight("A", seats=4), flight("B", seats=9, departure="2026-11-20T10:00"))
    assert assign_counts([a, b], 4) == [3, 1]


def test_assign_counts_respects_open_seats():
    a, b = flights_of(flight("A", seats=1, adjacent=1), flight("B", seats=2, adjacent=2, departure="2026-11-20T10:00"))
    assert assign_counts([a, b], 4) is None


def test_best_split_prefers_fewest_flights_then_earliest_final_arrival():
    a, b, c, d = flights_of(
        flight("A", departure="2026-11-18T08:00", arrival="2026-11-18T10:00", seats=2, adjacent=2),
        flight("B", departure="2026-11-18T09:00", arrival="2026-11-18T11:00", seats=1, adjacent=1),
        flight("C", departure="2026-11-19T08:00", arrival="2026-11-19T10:00", seats=2, adjacent=2),
        flight("D", departure="2026-11-18T12:00", arrival="2026-11-18T14:00", seats=2, adjacent=2),
    )
    split = best_split([a, b, c, d], 4, None)
    assert [(f.flight_no, n) for f, n in split] == [("A", 2), ("D", 2)]


def test_t01_split_shown_beside_r21_and_r20():
    flights = [
        flight("WN_TONIGHT", departure="2026-11-18T19:00", arrival="2026-11-18T22:00", seats=4, adjacent=3),
        flight("WN_MORNING", departure="2026-11-19T07:00", arrival="2026-11-19T10:00", seats=6, adjacent=4),
    ]
    res = result(run([booking(party_size=4)], flights))
    assert rules(res) == ["R-21", "R-22", "R-20"]
    assert plan(res["options"][1]) == [("WN_TONIGHT", 3), ("WN_MORNING", 1)]
    assert res["options"][1]["group_sizes"] == [3, 1]
    assert res["status"] == "agent_review"
    assert res["needs_agent_confirmation"] is True
    assert "split_consent_required" in res["reason_codes"]


def test_split_hidden_when_nobody_leaves_before_the_together_option():
    flights = [
        flight("WN_ADJ", departure="2026-11-18T19:00", seats=4, adjacent=4),
        flight("WN_LATER", departure="2026-11-19T07:00", seats=2, adjacent=2),
    ]
    res = result(run([booking(party_size=4)], flights))
    assert rules(res) == ["R-20"]
    assert "split_consent_required" not in res["reason_codes"]


def test_t06_no_flight_fits_the_party_so_the_split_is_the_option():
    flights = [
        flight("WN1", departure="2026-11-18T19:00", seats=2, adjacent=2),
        flight("WN2", departure="2026-11-19T07:00", seats=2, adjacent=2),
    ]
    res = result(run([booking(party_size=4)], flights))
    assert rules(res) == ["R-22"]
    assert plan(res["options"][0]) == [("WN1", 2), ("WN2", 2)]
    assert res["status"] == "agent_review"


def test_t02_note_about_children_does_not_block_the_split():
    flights = [flight("WN1", seats=2, adjacent=2), flight("WN2", departure="2026-11-20T10:00", seats=1, adjacent=1)]
    res = result(run([booking(party_size=3, note="Two children in party.")], flights))
    assert rules(res) == ["R-22"]


def test_t15_not_covered_party_is_not_split():
    flights = [flight("WN1", seats=2, adjacent=2), flight("WN2", departure="2026-11-20T10:00", seats=1, adjacent=1)]
    res = result(run([booking(party_size=3, waiver="false")], flights))
    assert res["status"] == "manual_review"
    assert res["options"] == []
    assert "split_not_covered" in res["reason_codes"]


def test_not_covered_party_still_gets_together_options():
    flights = [flight("WN1", seats=2, adjacent=2), flight("WN2", departure="2026-11-20T10:00", seats=3, adjacent=3, fare="100.00")]
    res = result(run([booking(party_size=3, waiver="false")], flights))
    assert rules(res) == ["R-20"]
    assert "split_not_covered" in res["reason_codes"]


def test_split_keeps_eligible_fare_treatment():
    flights = [flight("WN1", seats=2, adjacent=2), flight("WN2", departure="2026-11-20T10:00", seats=2, adjacent=2, fare_class_open="Anytime")]
    option = result(run([booking(party_size=4)], flights))["options"][0]
    assert option["fare"]["treatment"] == "eligible_no_difference"
    assert option["fare"]["class_differs"] is True
