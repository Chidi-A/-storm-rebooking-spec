"""Party seating, spec 5.4: R-20, R-21, R-28, and the display order of step 4."""

from conftest import booking, exclusions, flight, offered_flights, result, rules, run


def test_r20_needs_total_and_adjacent_seats():
    res = result(run([booking(party_size=4)], [flight("WN1", seats=4, adjacent=4)]))
    assert rules(res) == ["R-20"]
    option = res["options"][0]
    assert option["type"] == "together" and option["adjacent"] is True
    assert option["group_sizes"] == [4]
    assert res["status"] == "offered"


def test_r21_shown_when_earlier_than_the_r20_flight():
    flights = [flight("WN_EARLY", seats=4, adjacent=2), flight("WN_ADJ", departure="2026-11-20T10:00", seats=4, adjacent=4)]
    res = result(run([booking(party_size=4)], flights))
    together = [o for o in res["options"] if o["type"] == "together"]
    assert [(o["flights"][0]["flight_no"], o["rule"], o["adjacent"]) for o in together] == [
        ("WN_EARLY", "R-21", False),
        ("WN_ADJ", "R-20", True),
    ]
    assert together[0]["flights"][0]["open_seats_total"] == 4
    assert together[0]["flights"][0]["open_seats_adjacent_max"] == 2


def test_r21_not_shown_when_later_than_the_r20_flight():
    flights = [flight("WN_ADJ", seats=4, adjacent=4), flight("WN_LATE", departure="2026-11-20T10:00", seats=6, adjacent=2), flight("WN_ADJ2", departure="2026-11-21T10:00", seats=4, adjacent=4)]
    res = result(run([booking(party_size=4)], flights))
    assert offered_flights(res) == ["WN_ADJ", "WN_ADJ2"]


def test_r21_only_when_no_flight_has_an_adjacent_block():
    flights = [flight("WN1", seats=6, adjacent=2), flight("WN2", departure="2026-11-20T10:00", seats=6, adjacent=3)]
    res = result(run([booking(party_size=4)], flights))
    assert rules(res) == ["R-21", "R-21"]
    assert "no_adjacent_block_for_party" in res["reason_codes"]
    assert res["status"] == "offered"


def test_same_departure_breaks_ties_by_largest_adjacent_block():
    flights = [flight("WN_A", seats=6, adjacent=2), flight("WN_B", seats=6, adjacent=3)]
    assert offered_flights(result(run([booking(party_size=2)], flights))) == ["WN_B", "WN_A"]


def test_party_needs_enough_open_seats():
    flights = [flight("WN1", seats=4, adjacent=4), flight("WN_SMALL", departure="2026-11-20T10:00", seats=3, adjacent=3)]
    res = result(run([booking(party_size=4)], flights))
    assert offered_flights(res) == ["WN1"]
    assert exclusions(res)["WN_SMALL"] == "insufficient_party_capacity"


def test_small_earlier_flight_is_used_in_a_split_not_excluded():
    flights = [flight("WN_SMALL", seats=3, adjacent=3), flight("WN2", departure="2026-11-20T10:00", seats=4, adjacent=4)]
    res = result(run([booking(party_size=4)], flights))
    assert rules(res) == ["R-20", "R-22"]
    assert "WN_SMALL" not in exclusions(res)


def test_sit_together_note_is_shown_not_parsed():
    flights = [flight("WN1", seats=4, adjacent=2)]
    res = result(run([booking(party_size=4, note="Party of 4 must sit together.")], flights))
    assert rules(res) == ["R-21"]
    assert res["status"] == "offered"


def test_weather_risk_is_a_label_and_never_reranks():
    flights = [flight("WN_RISK", departure="2026-11-19T07:00", weather="true"), flight("WN_CLEAR", departure="2026-11-19T15:00")]
    res = result(run([booking(wheelchair="true", infant="true")], flights))
    assert offered_flights(res) == ["WN_RISK", "WN_CLEAR"]
    assert res["options"][0]["weather_risk"] is True
    assert res["options"][0]["flights"][0]["weather_risk"] is True


def test_wheelchair_flag_is_displayed_only():
    res = result(run([booking(party_size=2, wheelchair="true")], [flight("WN1", seats=2, adjacent=1)]))
    assert rules(res) == ["R-21"]
    assert res["status"] == "offered"


def test_infant_keeps_party_size_seats_until_agent_confirms():
    res = result(run([booking(party_size=3, infant="true")], [flight("WN1", seats=3, adjacent=2)]))
    assert res["seats_needed"] == 3
    assert res["status"] == "agent_review"
    assert "infant_seat_unconfirmed" in res["reason_codes"]


def test_confirmed_lap_infant_needs_one_seat_fewer():
    flights = [flight("WN1", seats=2, adjacent=2)]
    before = result(run([booking(party_size=3, infant="true")], flights))
    after = result(run([booking(party_size=3, infant="true")], flights, lap_infant=frozenset({"BKG-1"})))
    assert before["status"] == "manual_review"
    assert after["seats_needed"] == 2
    assert after["reason_codes"] == ["lap_infant_confirmed"]
    assert after["status"] == "offered"


def test_no_together_option_and_no_split_goes_to_manual_review():
    res = result(run([booking(party_size=5)], [flight("WN1", seats=4, adjacent=4), flight("WN2", status="cancelled")]))
    assert res["status"] == "manual_review"
    assert res["options"] == []
    assert "no_valid_flight" in res["reason_codes"]


def test_missing_waiver_flag_is_never_inferred():
    res = result(run([booking(waiver="")], [flight()]))
    assert res["status"] == "manual_review"
    assert res["reason_codes"] == ["waiver_eligible_missing"]


def test_at_most_three_options():
    flights = [flight(f"WN{i}", departure=f"2026-11-{18 + i}T10:00") for i in range(5)]
    res = result(run([booking()], flights))
    assert [o["rank"] for o in res["options"]] == [1, 2]
    assert offered_flights(res) == ["WN0", "WN1"]
