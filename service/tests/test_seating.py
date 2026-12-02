from conftest import booking, exclusions, flight, offered_flights, result, run


def test_party_needs_enough_open_seats():
    res = result(run([booking(party_size=4)], [flight("WN1", seats=3, adjacent=3), flight("WN2", departure="2026-11-20T10:00", seats=4, adjacent=4)]))
    assert exclusions(res)["WN1"] == "insufficient_party_capacity"
    assert offered_flights(res) == ["WN2"]


def test_party_without_together_constraint_is_offered_non_adjacent_seats():
    res = result(run([booking(party_size=4)], [flight("WN1", seats=6, adjacent=2)]))
    assert res["status"] == "offered"
    assert res["options"][0]["type"] == "together"
    assert res["options"][0]["group_sizes"] == [2, 1, 1]
    assert res["needs_agent_confirmation"] is False


def test_sit_together_note_requires_an_adjacent_block():
    flights = [flight("WN1", seats=6, adjacent=2), flight("WN2", departure="2026-11-20T10:00", seats=6, adjacent=4)]
    res = result(run([booking(party_size=4, note="Party of 4 must sit together.")], flights))
    assert offered_flights(res) == ["WN2"]
    assert res["options"][0]["type"] == "together"
    assert res["options"][0]["group_sizes"] == [4]
    assert res["status"] == "offered"


def test_infant_makes_party_sit_together_and_needs_agent_confirmation():
    flights = [flight("WN1", seats=6, adjacent=2), flight("WN2", departure="2026-11-20T10:00", seats=6, adjacent=3)]
    res = result(run([booking(party_size=3, infant="true")], flights))
    assert res["seats_needed"] == 3
    assert offered_flights(res) == ["WN2"]
    assert res["status"] == "agent_review"
    assert "infant_seat_unconfirmed" in res["reason_codes"]


def test_confirmed_lap_infant_needs_one_seat_fewer():
    flights = [flight("WN1", seats=6, adjacent=2), flight("WN2", departure="2026-11-20T10:00", seats=6, adjacent=3)]
    res = result(run([booking(party_size=3, infant="true")], flights, lap_infant=frozenset({"BKG-1"})))
    assert res["seats_needed"] == 2
    assert offered_flights(res) == ["WN1", "WN2"]
    assert res["reason_codes"] == ["lap_infant_confirmed"]
    assert res["status"] == "offered"


def test_no_valid_flight_goes_to_manual_review():
    res = result(run([booking(party_size=5)], [flight("WN1", seats=4, adjacent=4), flight("WN2", status="cancelled")]))
    assert res["status"] == "manual_review"
    assert res["options"] == []
    assert "no_valid_flight" in res["reason_codes"]


def test_weather_risk_drops_behind_no_risk_flights_the_same_day():
    flights = [
        flight("WN_RISK", departure="2026-11-19T07:00", weather="true"),
        flight("WN_CLEAR", departure="2026-11-19T15:00"),
        flight("WN_NEXT", departure="2026-11-20T07:00"),
    ]
    assert offered_flights(result(run([booking()], flights))) == ["WN_CLEAR", "WN_RISK", "WN_NEXT"]


def test_weather_risk_is_last_for_wheelchair_bookings():
    flights = [
        flight("WN_RISK", departure="2026-11-19T07:00", weather="true"),
        flight("WN_CLEAR", departure="2026-11-19T15:00"),
        flight("WN_NEXT", departure="2026-11-20T07:00"),
    ]
    res = result(run([booking(wheelchair="true")], flights))
    assert offered_flights(res) == ["WN_CLEAR", "WN_NEXT", "WN_RISK"]
    assert res["options"][2]["weather_risk"] is True


def test_wheelchair_passenger_stays_with_companion():
    flights = [flight("WN1", seats=4, adjacent=1), flight("WN2", departure="2026-11-20T10:00", seats=4, adjacent=2)]
    res = result(run([booking(party_size=2, wheelchair="true")], flights))
    assert exclusions(res)["WN1"] == "no_legal_split"
    assert offered_flights(res) == ["WN2"]


def test_solo_wheelchair_passenger_needs_no_pair():
    res = result(run([booking(party_size=1, wheelchair="true")], [flight("WN1", seats=1, adjacent=1)]))
    assert res["status"] == "offered"


def test_unrecognised_agent_note_needs_an_agent():
    res = result(run([booking(note="Land before 9pm local.")], [flight()]))
    assert res["status"] == "agent_review"
    assert res["reason_codes"] == ["agent_note_unreviewed"]


def test_missing_waiver_flag_is_never_inferred():
    res = result(run([booking(waiver="")], [flight()]))
    assert res["status"] == "manual_review"
    assert res["reason_codes"] == ["waiver_eligible_missing"]


def test_at_most_three_options():
    flights = [flight(f"WN{i}", departure=f"2026-11-{18 + i}T10:00") for i in range(5)]
    res = result(run([booking()], flights))
    assert [o["rank"] for o in res["options"]] == [1, 2, 3]
