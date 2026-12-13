"""Passenger message drafting. Non-decisional text only; never throws."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

import httpx

NAME = "{{PASSENGER_NAME}}"
BOOKING = "{{BOOKING_REF}}"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

Sender = Callable[[str, str, float], str]


@dataclass(frozen=True)
class DraftedMessage:
    booking_id: str
    body: str
    source: str
    model: str | None
    error: str | None

    def to_row(self) -> dict[str, Any]:
        return {
            "booking_id": self.booking_id,
            "body": self.body,
            "source": self.source,
            "model": self.model,
            "error": self.error,
        }


def is_free_model(model: str | None) -> bool:
    return bool(model) and model.endswith(":free")


def _first_option(result: dict[str, Any]) -> dict[str, Any] | None:
    if result["status"] == "manual_review" or not result["options"]:
        return None
    return result["options"][0]


def _plan(option: dict[str, Any]) -> str:
    """Spec R-38: for a split, each flight and how many of the party are on it."""
    if option["type"] != "split":
        flight = option["flights"][0]
        return f"{flight['flight_no']} departing {flight['departure_datetime']} local time"
    return "; ".join(
        f"{f['seats_assigned']} of your party on {f['flight_no']} departing {f['departure_datetime']} local time"
        for f in option["flights"]
    )


def template_message(result: dict[str, Any]) -> str:
    option = _first_option(result)
    if option is None:
        return f"Hello {NAME}, we are still working on a new flight for booking {BOOKING}. An agent will contact you."
    return (
        f"Hello {NAME}, we have a proposed plan for booking {BOOKING}: {_plan(option)}. "
        "An agent will confirm it with you before anything is booked."
    )


def build_prompt(result: dict[str, Any]) -> str:
    """Placeholders stand in for names and booking ids: free-tier providers may retain prompts."""
    option = _first_option(result)
    lines = [
        "Write a short, calm message to a passenger whose flight was cancelled by a snowstorm.",
        f'Start with "Hello {NAME}," and mention booking {BOOKING} once. Keep both placeholders exactly as written.',
        "Say an agent will confirm before anything is booked. Do not promise a seat, refund, or compensation.",
        f"Party size: {result['party_size'] if result['party_size'] is not None else 'unknown'}.",
    ]
    if option is None:
        lines.append("No flight has been found yet; an agent will follow up.")
    else:
        lines.append(f"Proposed plan: {_plan(option)}.")
        if option["type"] == "split":
            lines.append("The party would travel on more than one flight. Name every flight and how many travel on it.")
    return "\n".join(lines)


def fill_placeholders(body: str, passenger_name: str | None, booking_id: str) -> str:
    return body.replace(NAME, passenger_name or "there").replace(BOOKING, booking_id)


def draft_message(
    result: dict[str, Any],
    passenger_name: str | None,
    model: str | None,
    send: Sender | None,
    timeout_seconds: float = 8.0,
    retries: int = 2,
    backoff_seconds: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> DraftedMessage:
    booking_id = result["booking_id"]

    def fallback(error: str | None) -> DraftedMessage:
        body = fill_placeholders(template_message(result), passenger_name, booking_id)
        return DraftedMessage(booking_id, body, "template", None, error)

    if send is None:
        return fallback(None)
    if not is_free_model(model):
        return fallback(f'model "{model}" is not a :free model')

    prompt = build_prompt(result)
    last_error: str | None = None
    for attempt in range(retries + 1):
        try:
            body = send(prompt, model, timeout_seconds)
            if isinstance(body, str) and NAME in body and BOOKING in body:
                return DraftedMessage(booking_id, fill_placeholders(body.strip(), passenger_name, booking_id), "openrouter", model, None)
            last_error = "model reply was empty or dropped a placeholder"
        except Exception as error:  # noqa: BLE001 - any model failure falls back to the template
            last_error = f"{type(error).__name__}: {error}"
        if attempt < retries:
            sleep(backoff_seconds * 2**attempt)
    return fallback(last_error)


def openrouter_sender(api_key: str) -> Sender:
    def send(prompt: str, model: str, timeout_seconds: float) -> str:
        response = httpx.post(
            OPENROUTER_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": model, "messages": [{"role": "user", "content": prompt}]},
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return content if isinstance(content, str) else ""

    return send
