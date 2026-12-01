"""Who the current request is acting for. Set by authentication (core/auth.py); read by
services that record who did something (audit entries, created_by)."""

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: str | None
    role: str | None
    # From the GitHub login (Supabase user_metadata); used to decide workspace access.
    github_id: str | None = None
    github_login: str | None = None


# The signed-in user's email (or id) for this request; None for requests without a user.
current_actor: ContextVar[str | None] = ContextVar("current_actor", default=None)
