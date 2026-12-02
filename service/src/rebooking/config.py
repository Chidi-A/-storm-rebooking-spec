"""Settings from environment variables. No paths or credentials live in code."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes"}


def _optional(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


@dataclass(frozen=True)
class Settings:
    data_source: str
    policy_path: str | None
    cancelled_bookings_csv: str | None
    flight_availability_csv: str | None
    supabase_url: str | None
    supabase_service_role_key: str | None
    supabase_anon_key: str | None
    persist: bool
    draft_messages: bool
    openrouter_api_key: str | None
    openrouter_model: str | None
    openrouter_timeout_seconds: float
    openrouter_retries: int

    @classmethod
    def from_env(cls) -> "Settings":
        source = (_optional("DATA_SOURCE") or "csv").lower()
        if source not in {"csv", "supabase"}:
            raise ValueError("DATA_SOURCE must be csv or supabase")
        return cls(
            data_source=source,
            policy_path=_optional("POLICY_PATH"),
            cancelled_bookings_csv=_optional("CANCELLED_BOOKINGS_CSV"),
            flight_availability_csv=_optional("FLIGHT_AVAILABILITY_CSV"),
            supabase_url=_optional("SUPABASE_URL"),
            supabase_service_role_key=_optional("SUPABASE_SERVICE_ROLE_KEY"),
            supabase_anon_key=_optional("SUPABASE_ANON_KEY"),
            persist=_flag("PERSIST"),
            draft_messages=_flag("DRAFT_MESSAGES"),
            openrouter_api_key=_optional("OPENROUTER_API_KEY"),
            openrouter_model=_optional("OPENROUTER_MODEL"),
            openrouter_timeout_seconds=float(os.environ.get("OPENROUTER_TIMEOUT_SECONDS") or 8),
            openrouter_retries=int(os.environ.get("OPENROUTER_RETRIES") or 2),
        )

    def require(self, *names: str) -> None:
        missing = [n.upper() for n in names if not getattr(self, n)]
        if missing:
            raise RuntimeError(f"missing environment variables: {', '.join(missing)}")
