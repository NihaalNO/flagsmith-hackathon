"""Domain errors and their HTTP mapping.

Services raise these (the GitHub and Flagsmith clients' errors are UpstreamFailed too)
or the engine's LLMUnavailableError; `install_error_handlers` turns each into one HTTP
response shape, `{"detail": "..."}`, so routes never translate errors themselves.
"""

from typing import TypeVar

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from lifecycle_engine import LLMUnavailableError
from sqlalchemy.orm import Session



class DomainError(Exception):
    """A request the domain refuses. `status` is the HTTP status it maps to."""

    status = 400

    @property
    def detail(self) -> str:
        return str(self)


class Unauthorized(DomainError):
    status = 401


class Forbidden(DomainError):
    status = 403


class NotFound(DomainError):
    status = 404


class Conflict(DomainError):
    status = 409


class Invalid(DomainError):
    status = 422


class Unavailable(DomainError):
    """Something the API needs isn't configured (an LLM provider, the GitHub App)."""

    status = 503


class UpstreamFailed(DomainError):
    """An external service failed or refused. `service` prefixes the HTTP detail."""

    status = 502
    service = ""

    @property
    def detail(self) -> str:
        return f"{self.service}: {self}" if self.service else str(self)


M = TypeVar("M")


def get_or_404(db: Session, model: type[M], id_: str, label: str | None = None) -> M:
    row = db.get(model, id_)
    if row is None:
        raise NotFound(f"{label or model.__name__} not found")
    return row


def install_error_handlers(app: FastAPI) -> None:
    def detail(status: int, message: str) -> JSONResponse:
        return JSONResponse({"detail": message}, status_code=status)

    @app.exception_handler(DomainError)
    async def domain(_: Request, exc: DomainError):
        return detail(exc.status, exc.detail)

    @app.exception_handler(LLMUnavailableError)
    async def llm(_: Request, exc: LLMUnavailableError):
        return detail(502, f"LLM: {exc}")
