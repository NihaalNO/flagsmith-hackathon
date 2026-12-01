from __future__ import annotations

from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from ..errors import EngineError
from ..schemas.common import ErrorDetail, ErrorResponse

__all__ = ["EngineError", "RepositoryNotFound", "PathNotAllowed", "CommandsNotAllowed", "MissingInput", "to_error"]


class RepositoryNotFound(EngineError):
    code, http_status = "repository_not_found", 404


class PathNotAllowed(EngineError):
    code, http_status = "path_not_allowed", 403


class CommandsNotAllowed(EngineError):
    code, http_status = "commands_not_allowed", 403


class MissingInput(EngineError):
    code, http_status = "missing_input", 422


def to_error(exc: Exception) -> tuple[int, ErrorResponse]:
    """HTTP status and shared-format body for an exception raised while serving a request."""
    if isinstance(exc, EngineError):
        return exc.http_status, ErrorResponse(error=ErrorDetail(code=exc.code, message=str(exc), details=exc.details))
    if isinstance(exc, (ValidationError, RequestValidationError)):  # the request, or input checked inside the engine
        errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return 422, ErrorResponse(error=ErrorDetail(code="validation_error", message="invalid input", details={"errors": errors}))
    return 500, ErrorResponse(error=ErrorDetail(code="internal_error", message="unexpected engine error"))
