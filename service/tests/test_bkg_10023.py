"""BKG-10023: party of 4 with an infant, DEN to HOU. No DEN-HOU flight has 4 adjacent seats.

Rows are copied verbatim from the storm files.
"""

import json

from conftest import exclusions, offered_flights, plan, result, rules, run

BOOKING = "BKG-10023,4,A. Nkemelu,WN3041,DEN,HOU,2026-11-16T08:55:00,2026-11-16T05:10:00,Wanna Get Away,1072.00,true,,true,false,true,None,false,2026-11-18T10:30:00,Party of 4 must sit together."

DEN_HOU = [
    "WN1006,DEN,HOU,2026-11-18T07:20,2026-11-18T10:45,737-700,4,2,Wanna Get Away Plus,219.00,scheduled,false",
    "WN1020,DEN,HOU,2026-11-18T14:50,2026-11-18T18:15,737-800,6,2,Wanna Get Away,187.00,scheduled,false",
    "WN1046,DEN,HOU,2026-11-19T07:20,2026-11-19T10:45,737 MAX 8,3,3,Anytime,288.00,scheduled,false",
    "WN1060,DEN,HOU,2026-11-19T14:50,2026-11-19T18:15,737-800,0,0,Anytime,317.00,scheduled,false",
    "WN1086,DEN,HOU,2026-11-20T07:20,2026-11-20T10:45,737-700,9,2,Wanna Get Away,171.00,scheduled,false",
    "WN1100,DEN,HOU,2026-11-20T14:50,2026-11-20T18:15,737 MAX 8,1,1,Business Select,421.00,scheduled,false",
    "WN1126,DEN,HOU,2026-11-21T07:20,2026-11-21T10:45,737-800,7,2,Wanna Get Away Plus,212.00,scheduled,false",
    "WN1140,DEN,HOU,2026-11-21T14:50,2026-11-21T18:15,737 MAX 8,13,3,Wanna Get Away,151.00,scheduled,false",
]


def test_party_of_four_with_no_adjacent_block_gets_two_same_flight_options():
    res = result(run([BOOKING], DEN_HOU), "BKG-10023")

    assert res["status"] == "agent_review"
    assert (res["party_size"], res["seats_needed"]) == (4, 4)
    assert res["reason_codes"] == ["infant_seat_unconfirmed", "no_adjacent_block_for_party"]

    # No candidate leaves before WN1020, so no split can get anyone out earlier (R-22).
    assert rules(res) == ["R-21", "R-21"]
    assert offered_flights(res) == ["WN1020", "WN1086"]
    first = res["options"][0]["flights"][0]
    assert (first["seats_assigned"], first["open_seats_total"], first["open_seats_adjacent_max"]) == (4, 6, 2)
    assert res["options"][0]["fare"]["treatment"] == "eligible_no_difference"

    assert exclusions(res) == {
        "WN1006": "before_earliest_acceptable",
        "WN1046": "insufficient_party_capacity",
        "WN1060": "no_capacity",
        "WN1100": "insufficient_party_capacity",
    }


def test_output_carries_no_passenger_name():
    assert "Nkemelu" not in json.dumps(result(run([BOOKING], DEN_HOU), "BKG-10023"))


def test_confirmed_lap_infant_finds_an_adjacent_flight_and_a_split():
    res = result(run([BOOKING], DEN_HOU, lap_infant=frozenset({"BKG-10023"})), "BKG-10023")
    assert res["seats_needed"] == 3
    assert rules(res) == ["R-21", "R-22", "R-20"]
    assert offered_flights(res) == ["WN1020", "WN1020", "WN1046"]
    assert plan(res["options"][1]) == [("WN1020", 2), ("WN1046", 1)]
    assert res["status"] == "agent_review"
    assert res["reason_codes"] == ["lap_infant_confirmed", "split_consent_required"]
