"""Fare treatment, spec R-17 to R-19b and tests T-07, T-08, T-17."""

from conftest import booking, flight, result, run


def fare(res: dict, rank: int = 1) -> dict:
    return res["options"][rank - 1]["fare"]


def test_eligible_is_a_settled_result():
    res = result(run([booking(fare_paid="100.00")], [flight(fare="999.00")]))
    assert fare(res)["treatment"] == "eligible_no_difference"
    assert fare(res)["difference_usd"] == 0.0
    assert fare(res)["message"] == "No fare difference. No change fee. Original fare carries over."
    assert res["status"] == "offered"


def test_eligible_class_difference_is_allowed_and_shown():
    res = result(run([booking()], [flight(fare_class_open="Business Select")]))
    assert fare(res)["treatment"] == "eligible_no_difference"
    assert (fare(res)["fare_class"], fare(res)["fare_class_open"], fare(res)["class_differs"]) == (
        "Wanna Get Away",
        "Business Select",
        True,
    )


def test_t07_not_covered_party_difference_is_collected():
    res = result(run([booking(party_size=2, waiver="false", fare_paid="300.00")], [flight(fare="175.50")]))
    assert fare(res)["treatment"] == "collect"
    assert fare(res)["difference_usd"] == 51.0
    assert fare(res)["message"] == "Collect $51.00."
    assert res["status"] == "agent_review"
    assert "fare_collect_required" in res["reason_codes"]


def test_t08_anytime_single_same_rule():
    res = result(run([booking(party_size=1, waiver="false", fare_class="Anytime", fare_paid="250.00")], [flight(fare="300.00", fare_class_open="Anytime")]))
    assert (fare(res)["treatment"], fare(res)["difference_usd"]) == ("collect", 50.0)


def test_r18_lower_fare_goes_to_a_lead():
    res = result(run([booking(party_size=2, waiver="false", fare_paid="400.00")], [flight(fare="150.00")]))
    assert fare(res)["treatment"] == "lower_fare_confirm_with_lead"
    assert fare(res)["difference_usd"] == -100.0
    assert "fare_lower_confirm_with_lead" in res["reason_codes"]


def test_equal_fare_needs_no_action():
    res = result(run([booking(party_size=2, waiver="false", fare_paid="300.00")], [flight(fare="150.00")]))
    assert fare(res)["treatment"] == "no_difference"
    assert res["status"] == "offered"


def test_t17_class_mismatch_computes_no_amount():
    res = result(run([booking(waiver="false")], [flight(fare_class_open="Anytime", fare="500.00")]))
    assert fare(res)["treatment"] == "class_mismatch_no_amount"
    assert fare(res)["difference_usd"] is None
    assert fare(res)["message"] == "Open fare is for Anytime; original-class price is not in the extract."
    assert "fare_class_mismatch" in res["reason_codes"]


def test_blank_fare_paid_is_not_filled_in():
    res = result(run([booking(waiver="false", fare_paid="")], [flight()]))
    assert fare(res)["treatment"] == "fare_paid_missing"
    assert fare(res)["difference_usd"] is None
    assert res["status"] == "agent_review"


def test_loyalty_tier_never_changes_the_fare():
    a = result(run([booking(waiver="false")], [flight(fare="200.00")]))
    b_line = booking(waiver="false").replace(",None,false,", ",A-List Preferred,false,")
    b = result(run([b_line], [flight(fare="200.00")]))
    assert fare(a) == fare(b)
