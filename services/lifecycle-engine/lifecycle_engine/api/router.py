"""FastAPI router for the engine's own HTTP service (the dev app in api/app.py mounts it).

The FlagPilot backend doesn't use it: it calls the engine in-process through the public
module `lifecycle_engine`. The HTTP contract is docs/openapi.json (scripts/export_openapi.py).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from ..schemas.analysis import FlagAnalysisReport
from ..schemas.api import (
    AnalyzeFlagRequest,
    CleanupPlanRequest,
    CleanupPlanResponse,
    DetectStaleRequest,
    DiscoverRequest,
    EvaluateLifecycleRequest,
    GeneratePatchRequest,
    StaleDetectionResponse,
    TransitionRequest,
    VerifyCleanupRequest,
)
from ..errors import EngineError
from ..schemas.common import ErrorDetail, ErrorResponse
from ..schemas.discovery import ScanResult
from ..schemas.lifecycle import FlagLifecycle, LifecycleEvaluation
from ..schemas.patch import CleanupPatch
from ..schemas.verification import VerificationResult
from .errors import to_error
from .service import EngineService

ERRORS = {code: {"model": ErrorResponse} for code in (403, 404, 409, 422, 500)}
log = logging.getLogger(__name__)


def _response(exc: Exception) -> JSONResponse:
    status, body = to_error(exc)
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


def _call(fn, req):
    try:
        return fn(req)
    except (EngineError, ValidationError) as exc:  # expected: the caller's request can't be served
        return _response(exc)
    except Exception as exc:  # a bug: keep the traceback, answer in the shared error format
        log.exception("engine request failed")
        return _response(exc)


def add_error_handlers(app: FastAPI) -> None:
    """Answer request-body validation errors in the shared error format too (FastAPI's default
    is `{"detail": [...]}`). Call once on the app that mounts the router."""

    async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _response(exc)

    app.add_exception_handler(RequestValidationError, invalid_request)


def create_router(service: EngineService) -> APIRouter:
    """Routes over `service`. The service carries the security settings (allowed roots,
    request commands), so it must be built deliberately; there is no default."""
    svc = service
    r = APIRouter()

    @r.post("/discover", response_model=ScanResult, responses=ERRORS, summary="Scan repositories for Flagsmith flag references")
    def discover(req: DiscoverRequest):
        return _call(svc.discover, req)

    @r.post("/flags/analyze", response_model=FlagAnalysisReport, responses=ERRORS, summary="Code intelligence report for one flag")
    def analyze(req: AnalyzeFlagRequest):
        return _call(svc.analyze_flag, req)

    @r.post("/lifecycle/evaluate", response_model=LifecycleEvaluation, responses=ERRORS, summary="Suggest a lifecycle state (never applied)")
    def evaluate(req: EvaluateLifecycleRequest):
        return _call(svc.evaluate_lifecycle, req)

    @r.post("/lifecycle/transition", response_model=FlagLifecycle, responses=ERRORS, summary="Apply an evidence-gated transition")
    def transition(req: TransitionRequest):
        return _call(svc.transition, req)

    @r.post("/stale/detect", response_model=StaleDetectionResponse, responses=ERRORS, summary="Evaluate flags against the stale policy")
    def stale(req: DetectStaleRequest):
        return _call(svc.detect_stale, req)

    @r.post("/cleanup/plan", response_model=CleanupPlanResponse, responses=ERRORS, summary="Evidence-backed cleanup plan")
    def plan(req: CleanupPlanRequest):
        return _call(svc.cleanup_plan, req)

    @r.post("/cleanup/patch", response_model=CleanupPatch, responses=ERRORS, summary="Suggested patch for review (not applied)")
    def patch(req: GeneratePatchRequest):
        return _call(svc.generate_patch, req)

    @r.post("/cleanup/verify", response_model=VerificationResult, responses=ERRORS, summary="Verify a patch in an isolated workspace")
    def verify(req: VerifyCleanupRequest):
        return _call(svc.verify_cleanup, req)

    return r
