"""`EngineService`: the callable interface the shared backend uses.

Framework-free; `router.py` exposes it over FastAPI. The service is stateless:
lifecycle records and findings are returned for the backend to persist.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..agents.llm import LLMProvider
from ..analyzers.code_intelligence import CodeIntelligence
from ..cleanup.patcher import PatchGenerator
from ..cleanup.verifier import CleanupVerifier
from ..discovery.scanner import CodebaseSnapshot
from ..pipeline import FlagCase
from ..schemas.analysis import FlagAnalysisReport
from ..schemas.api import (
    AnalyzeFlagRequest,
    CleanupPlanRequest,
    CleanupPlanResponse,
    DetectStaleRequest,
    DiscoverRequest,
    EvaluateLifecycleRequest,
    FlagCaseRequest,
    GeneratePatchRequest,
    StaleDetectionResponse,
    TransitionRequest,
    VerifyCleanupRequest,
)
from ..schemas.discovery import RepositoryTarget, ScanResult
from ..schemas.lifecycle import FlagLifecycle, LifecycleEvaluation
from ..schemas.patch import CleanupPatch
from ..schemas.stale import CleanupDirection, StaleStatus
from ..schemas.verification import CommandSpec, VerificationResult
from ..state_machine.machine import LifecycleStateMachine
from .errors import CommandsNotAllowed, MissingInput, PathNotAllowed, RepositoryNotFound


@dataclass
class EngineSettings:
    # Repository checkouts must live under one of these. Empty = any path (development only).
    allowed_roots: list[Path] = field(default_factory=list)
    # HTTP callers may not supply commands to execute unless an operator enables this.
    allow_request_commands: bool = False
    # Operator-configured test/static commands, run during verification.
    server_commands: list[CommandSpec] = field(default_factory=list)


class EngineService:
    def __init__(self, settings: EngineSettings | None = None, llm: LLMProvider | None = None):
        self.settings = settings or EngineSettings()
        self.llm = llm
        self.machine = LifecycleStateMachine()

    # -- helpers --------------------------------------------------------------
    def _targets(self, targets: list[RepositoryTarget]) -> list[RepositoryTarget]:
        for t in targets:
            root = Path(t.root_path).resolve()
            if not root.is_dir():
                raise RepositoryNotFound(f"repository checkout not found for '{t.repository}'", repository=t.repository)
            if self.settings.allowed_roots and not any(root.is_relative_to(a.resolve()) for a in self.settings.allowed_roots):
                raise PathNotAllowed(f"repository path for '{t.repository}' is outside the allowed roots", repository=t.repository)
        return targets

    def _intel(self, targets: list[RepositoryTarget]) -> CodeIntelligence:
        return CodeIntelligence(CodebaseSnapshot(self._targets(targets)))

    def _case(self, req: FlagCaseRequest) -> FlagCase:
        return FlagCase(self._intel(req.repositories), req.flag_name, config=req.configuration, lifecycle=req.lifecycle,
                        coverage=req.coverage, policy=req.policy, now=req.as_of)

    # -- operations -------------------------------------------------------------
    def discover(self, req: DiscoverRequest) -> ScanResult:
        return CodebaseSnapshot(self._targets(req.repositories)).scan

    def analyze_flag(self, req: AnalyzeFlagRequest) -> FlagAnalysisReport:
        return self._intel(req.repositories).analyze(req.flag_name, req.configuration)

    def evaluate_lifecycle(self, req: EvaluateLifecycleRequest) -> LifecycleEvaluation:
        return self._case(req).lifecycle_evaluation(self.machine)

    def transition(self, req: TransitionRequest) -> FlagLifecycle:
        if req.override:
            return self.machine.override(req.lifecycle, req.to_state, actor=req.actor, justification=req.reason,
                                         approvals=req.approvals, evidence=req.evidence)
        return self.machine.transition(req.lifecycle, req.to_state, actor=req.actor, reason=req.reason,
                                       evidence=req.evidence, approvals=req.approvals)

    def detect_stale(self, req: DetectStaleRequest) -> StaleDetectionResponse:
        intel = self._intel(req.repositories)
        configs = {c.flag_name: c for c in req.configurations}
        names = set(configs)
        if req.include_unconfigured_code_flags:
            names |= {r.flag_name for r in intel.snapshot.scan.references if r.flag_name}
        findings = [FlagCase(intel, n, config=configs.get(n), lifecycle=req.lifecycles.get(n), coverage=req.coverage,
                             policy=req.policy, now=req.as_of).stale for n in sorted(names)]
        findings.sort(key=lambda f: (-f.status.rank, -f.confidence, f.flag_name))
        counts = {s: sum(f.status == s for f in findings) for s in StaleStatus}
        return StaleDetectionResponse(scan_id=intel.snapshot.scan.scan_id, findings=findings, counts=counts)

    def cleanup_plan(self, req: CleanupPlanRequest) -> CleanupPlanResponse:
        case = self._case(req)
        patch = case.patch() if req.include_patch else None
        plan = case.plan(self.llm if req.use_llm else None, patch)
        return CleanupPlanResponse(plan=plan, stale_finding=case.stale, analysis=case.analysis, patch=patch)

    def generate_patch(self, req: GeneratePatchRequest) -> CleanupPatch:
        targets = self._targets(req.repositories)
        direction, inline, config = req.direction, req.inline_value, req.configuration
        if direction is None and config is not None and config.uniform_production_state() is not None:
            direction = CleanupDirection.keeping(config.uniform_production_state())
        if direction is None:
            raise MissingInput("cleanup direction is required (or a configuration with a uniform production state)")
        if direction == CleanupDirection.INLINE_VALUE and inline is None and config is not None:
            same, inline = config.uniform_production_value()
            if not same:
                raise MissingInput("production values differ; provide inline_value explicitly")
        return PatchGenerator(CodebaseSnapshot(targets)).generate(req.flag_name, direction, inline_value=inline)

    def verify_cleanup(self, req: VerifyCleanupRequest) -> VerificationResult:
        targets = self._targets(req.repositories)
        if req.commands and not self.settings.allow_request_commands:
            raise CommandsNotAllowed("request-supplied commands are disabled; configure server_commands instead")
        commands = [*self.settings.server_commands, *(req.commands if self.settings.allow_request_commands else [])]
        verifier = CleanupVerifier(targets, commands=commands, auto_detect_tests=req.auto_detect_tests,
                                   require_tests=req.require_tests, dynamic_reference_reviews=req.dynamic_reference_reviews)
        return verifier.verify(req.patch)
