import pytest

from conftest import booking, exclusions, flight, offered_flights, result, run
from rebooking.splitting import partition_party

TOGETHER = "Party of 4 must sit together."


@pytest.mark.parametrize(
    ("seats", "adjacent", "pairs", "expected"),
    [
        (4, 4, 0, [4]),
        (4, 3, 0, [3, 1]),
        (4, 2, 0, [2, 1, 1]),
        (4, 3, 1, [3, 1]),
        (4, 3, 2, None),
        (2, 1, 1, None),
        (3, 0, 0, None),
    ],
)
def test_partition_fills_largest_block_first(seats, adjacent, pairs, expected):
    assert partition_party(seats, adjacent, pairs) == expected


def test_no_split_when_a_flight_seats_the_party_together():
    flights = [flight("WN_EARLY", seats=6, adjacent=3), flight("WN_LATE", departure="2026-11-21T10:00", seats=6, adjacent=4)]
    res = result(run([booking(party_size=4, note=TOGETHER)], flights))
    assert [(o["flights"][0]["flight_no"], o["type"]) for o in res["options"]] == [("WN_LATE", "together")]
    assert "no_adjacent_block_for_party" not in res["reason_codes"]


def test_split_is_proposed_only_when_no_flight_fits_and_needs_an_agent():
    res = result(run([booking(party_size=4, note=TOGETHER)], [flight("WN1", seats=6, adjacent=3)]))
    assert res["status"] == "agent_review"
    assert res["needs_agent_confirmation"] is True
    assert "no_adjacent_block_for_party" in res["reason_codes"]
    option = res["options"][0]
    assert option["type"] == "split"
    assert option["group_sizes"] == [3, 1]
    assert option["flights"] == [{"flight_no": "WN1", "departure_datetime": "2026-11-19T10:00", "seats_assigned": 4}]


def test_fewest_groups_rank_first_then_earliest():
    flights = [
        flight("WN_2_1_1", departure="2026-11-18T12:00", seats=6, adjacent=2),
        flight("WN_3_1_LATE", departure="2026-11-21T12:00", seats=6, adjacent=3),
        flight("WN_3_1", departure="2026-11-20T12:00", seats=6, adjacent=3),
    ]
    res = result(run([booking(party_size=4, note=TOGETHER)], flights))
    assert offered_flights(res) == ["WN_3_1", "WN_3_1_LATE", "WN_2_1_1"]


def test_infant_pair_must_fit_in_the_adjacent_block():
    flights = [flight("WN1", seats=6, adjacent=1), flight("WN2", departure="2026-11-20T10:00", seats=6, adjacent=2)]
    res = result(run([booking(party_size=3, infant="true")], flights))
    assert exclusions(res)["WN1"] == "no_legal_split"
    assert [o["group_sizes"] for o in res["options"]] == [[2, 1]]


def test_infant_and_wheelchair_need_two_pairs_in_the_block():
    flights = [flight("WN1", seats=6, adjacent=3), flight("WN2", departure="2026-11-20T10:00", seats=6, adjacent=4)]
    res = result(run([booking(party_size=5, infant="true", wheelchair="true")], flights))
    assert exclusions(res)["WN1"] == "no_legal_split"
    assert [o["group_sizes"] for o in res["options"]] == [[4, 1]]


def test_not_covered_booking_is_not_split():
    res = result(run([booking(party_size=4, waiver="false", note=TOGETHER)], [flight("WN1", seats=6, adjacent=3)]))
    assert res["status"] == "manual_review"
    assert res["options"] == []
    assert "split_not_covered" in res["reason_codes"]
