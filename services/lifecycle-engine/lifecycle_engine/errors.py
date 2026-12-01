"""The engine's error base: a machine-readable code, details and the HTTP status it maps to.

Lifecycle errors (state machine) and request errors (API service) both derive from it, so
the API turns any of them into the shared error format the same way.
"""

from __future__ import annotations


class EngineError(Exception):
    code = "engine_error"
    http_status = 400

    def __init__(self, message: str, **details):
        super().__init__(message)
        self.details = details
