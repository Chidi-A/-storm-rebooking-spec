from rebooking.messages import BOOKING, NAME, draft_message

RESULT = {
    "booking_id": "BKG-10023",
    "status": "agent_review",
    "party_size": 4,
    "options": [
        {
            "type": "split",
            "flights": [
                {"flight_no": "WN1140", "departure_datetime": "2026-11-21T14:50", "seats_assigned": 3},
                {"flight_no": "WN1141", "departure_datetime": "2026-11-21T16:00", "seats_assigned": 1},
            ],
        }
    ],
}


def no_sleep(_seconds):
    pass


def test_non_free_model_is_never_called():
    calls = []
    msg = draft_message(RESULT, "A. Nkemelu", "openai/gpt-5", lambda *a: calls.append(a) or "x", sleep=no_sleep)
    assert calls == []
    assert msg.source == "template"
    assert "not a :free model" in msg.error


def test_prompt_carries_placeholders_not_pii():
    prompts = []

    def send(prompt, model, timeout):
        prompts.append(prompt)
        return f"Hello {NAME}, booking {BOOKING} has a proposed flight."

    msg = draft_message(RESULT, "A. Nkemelu", "vendor/model:free", send, sleep=no_sleep)
    assert "Nkemelu" not in prompts[0] and "BKG-10023" not in prompts[0]
    assert msg.source == "openrouter"
    assert msg.body == "Hello A. Nkemelu, booking BKG-10023 has a proposed flight."


def test_failures_retry_then_fall_back_to_template():
    attempts = []

    def send(prompt, model, timeout):
        attempts.append(timeout)
        raise TimeoutError("timed out")

    msg = draft_message(RESULT, "A. Nkemelu", "vendor/model:free", send, timeout_seconds=3, retries=2, sleep=no_sleep)
    assert attempts == [3, 3, 3]
    assert msg.source == "template"
    assert "WN1140" in msg.body and "A. Nkemelu" in msg.body and "BKG-10023" in msg.body
    assert "TimeoutError" in msg.error


def test_split_notification_names_each_flight_and_count():
    msg = draft_message(RESULT, "A. Nkemelu", None, None)
    assert "3 of your party on WN1140 departing 2026-11-21T14:50" in msg.body
    assert "1 of your party on WN1141 departing 2026-11-21T16:00" in msg.body


def test_reply_that_drops_a_placeholder_is_rejected():
    msg = draft_message(RESULT, "A. Nkemelu", "vendor/model:free", lambda *a: "Hi there", retries=0, sleep=no_sleep)
    assert msg.source == "template"


def test_no_sender_uses_template_without_error():
    msg = draft_message({**RESULT, "status": "manual_review", "options": []}, None, "vendor/model:free", None)
    assert msg.source == "template" and msg.error is None
    assert msg.body.startswith("Hello there,")
