"""BKG-10023: party of 4 with an infant, DEN to HOU, must sit together. No DEN-HOU flight has 4 adjacent seats.

Rows are copied verbatim from the storm files.
"""

import json

from conftest import exclusions, offered_flights, result, run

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


def test_party_of_four_with_no_adjacent_block_gets_split_options_for_an_agent():
    res = result(run([BOOKING], DEN_HOU), "BKG-10023")

    assert res["status"] == "agent_review"
    assert res["needs_agent_confirmation"] is True
    assert res["party_size"] == 4
    assert res["seats_needed"] == 4
    assert res["reason_codes"] == ["infant_seat_unconfirmed", "no_adjacent_block_for_party"]

    assert offered_flights(res) == ["WN1140", "WN1020", "WN1086"]
    assert [o["group_sizes"] for o in res["options"]] == [[3, 1], [2, 1, 1], [2, 1, 1]]
    assert all(o["type"] == "split" for o in res["options"])
    assert res["options"][0] == {
        "rank": 1,
        "type": "split",
        "flights": [{"flight_no": "WN1140", "departure_datetime": "2026-11-21T14:50", "seats_assigned": 4}],
        "group_sizes": [3, 1],
        "base_fare_usd": 151.0,
        "weather_risk": False,
    }

    assert exclusions(res) == {
        "WN1006": "before_earliest_acceptable",
        "WN1046": "insufficient_party_capacity",
        "WN1060": "no_capacity",
        "WN1100": "insufficient_party_capacity",
    }


def test_output_carries_no_passenger_name():
    res = result(run([BOOKING], DEN_HOU), "BKG-10023")
    assert "Nkemelu" not in json.dumps(res)


def test_confirmed_lap_infant_finds_three_adjacent_seats():
    res = result(run([BOOKING], DEN_HOU, lap_infant=frozenset({"BKG-10023"})), "BKG-10023")
    assert res["seats_needed"] == 3
    assert res["status"] == "offered"
    assert offered_flights(res) == ["WN1046", "WN1140"]
    assert all(o["type"] == "together" for o in res["options"])
