import pytest
from fastapi.testclient import TestClient

from conftest import BOOKING_HEADER, FLIGHT_HEADER, booking, flight
from rebooking import auth
from rebooking.api import app
from rebooking.config import Settings

POLICY_YAML = """
policy_id: TEST-POLICY
waiver: {in_force_through: 2026-11-23}
travel_window: {from: 2026-11-18, to: 2026-11-23}
flight_rules: {usable_flight_status: [scheduled, delayed]}
"""


@pytest.fixture
def settings(tmp_path):
    bookings = tmp_path / "bookings.csv"
    flights = tmp_path / "flights.csv"
    policy = tmp_path / "policy.yaml"
    bookings.write_text("\n".join([BOOKING_HEADER, booking("BKG-1", party_size=3, infant="true"), booking("BKG-2")]) + "\n")
    flights.write_text("\n".join([FLIGHT_HEADER, flight("WN1", seats=6, adjacent=2), "WN9,DEN,HOU,2026"]) + "\n")
    policy.write_text(POLICY_YAML)
    return Settings(
        data_source="csv",
        policy_path=str(policy),
        cancelled_bookings_csv=str(bookings),
        flight_availability_csv=str(flights),
        supabase_url="https://example.supabase.co",
        supabase_service_role_key=None,
        supabase_anon_key="anon",
        persist=False,
        draft_messages=False,
        openrouter_api_key=None,
        openrouter_model=None,
        openrouter_timeout_seconds=1,
        openrouter_retries=0,
    )


@pytest.fixture
def client(settings):
    app.dependency_overrides[auth.get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health_needs_no_token(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_runs_need_a_token(client):
    assert client.post("/runs").status_code == 401


def test_non_agent_is_forbidden(client, monkeypatch):
    monkeypatch.setattr(auth, "fetch_supabase_user", lambda s, t: {"app_metadata": {"role": "customer"}})
    assert client.post("/runs", headers={"Authorization": "Bearer t"}).status_code == 403


def test_agent_gets_one_object_per_booking(client, monkeypatch):
    monkeypatch.setattr(auth, "fetch_supabase_user", lambda s, t: {"app_metadata": {"role": "agent"}})
    body = client.post("/runs", headers={"Authorization": "Bearer t"}).json()
    assert [b["booking_id"] for b in body["bookings"]] == ["BKG-1", "BKG-2"]
    assert body["summary"]["quarantined_seat_rows"][0]["raw_line"] == "WN9,DEN,HOU,2026"
    assert body["run_id"] is None


def test_agent_confirms_lap_infant_for_one_booking(client, monkeypatch):
    monkeypatch.setattr(auth, "fetch_supabase_user", lambda s, t: {"app_metadata": {"role": "agent"}})
    headers = {"Authorization": "Bearer t"}
    before = client.get("/bookings/BKG-1/options", headers=headers).json()
    after = client.get("/bookings/BKG-1/options?lap_infant_confirmed=true", headers=headers).json()
    assert (before["status"], before["seats_needed"]) == ("agent_review", 3)
    assert (after["status"], after["seats_needed"]) == ("offered", 2)
    assert client.get("/bookings/BKG-404/options", headers=headers).status_code == 404


def test_call_date_after_waiver_routes_every_booking(client, monkeypatch):
    monkeypatch.setattr(auth, "fetch_supabase_user", lambda s, t: {"app_metadata": {"role": "agent"}})
    body = client.post("/runs?call_date=2026-12-01", headers={"Authorization": "Bearer t"}).json()
    assert {b["status"] for b in body["bookings"]} == {"manual_review"}
    assert body["summary"]["call_date"] == "2026-12-01"
