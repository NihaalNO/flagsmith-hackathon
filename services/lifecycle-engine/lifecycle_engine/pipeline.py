"""One flag through the engine: code analysis, stale assessment, lifecycle evaluation,
the cleanup patch, the cleanup plan and the verdict.

Every consumer (the engine's own service, the CLI and the FlagPilot backend) runs a flag
through `FlagCase`, so the order of the stages and the rules that connect them (which
policy the evaluator uses, when a patch may be generated) live in one place.
"""

from __future__ import annotations

from datetime import datetime

from .agents.llm import LLMProvider
from .agents.planner import CleanupPlanner
from .agents.verdict import assess_flag
from .analyzers.code_intelligence import CodeIntelligence
from .cleanup.patcher import PatchGenerator
from .policies.stale_detector import StaleFlagDetector
from .schemas.flags import ConsumerCoverage, FlagConfiguration
from .schemas.lifecycle import FlagLifecycle, LifecycleEvaluation
from .schemas.patch import CleanupPatch
from .schemas.planning import CleanupPlan
from .schemas.stale import StalePolicy
from .schemas.verdict import ExperimentStatusInput, FlagVerdict
from .state_machine.evaluator import evaluate_lifecycle
from .state_machine.machine import LifecycleStateMachine

class FlagCase:
    """A flag analysed over one parsed codebase. The code analysis and stale finding are
    computed up front (deterministic, cheap); the later stages are computed on request."""

    def __init__(self, intel: CodeIntelligence, flag_name: str, *, config: FlagConfiguration | None = None,
                 lifecycle: FlagLifecycle | None = None, coverage: ConsumerCoverage | None = None,
                 policy: StalePolicy | None = None, now: datetime | None = None):
        self.intel = intel
        self.flag_name = flag_name
        self.config = config
        self.lifecycle = lifecycle
        self.policy = policy or StalePolicy()
        self.now = now
        self.coverage = coverage or ConsumerCoverage(scanned_repositories=[t.repository for t in intel.snapshot.targets])
        self.analysis = intel.analyze(flag_name, config)
        self.stale = StaleFlagDetector(self.policy).evaluate(
            flag_name, config=config, analysis=self.analysis, lifecycle=lifecycle, coverage=self.coverage, now=now)

    @property
    def scan_errors(self):
        """Files that couldn't be read or parsed while scanning (analysis is partial there)."""
        return self.intel.snapshot.scan.errors

    def lifecycle_evaluation(self, machine: LifecycleStateMachine | None = None) -> LifecycleEvaluation:
        return evaluate_lifecycle(self.flag_name, lifecycle=self.lifecycle, config=self.config, analysis=self.analysis,
                                  stale=self.stale, policy=self.policy,
                                  machine=machine, now=self.now)

    def patch(self) -> CleanupPatch | None:
        """The cleanup patch, or None when the stale assessment doesn't allow one."""
        if not (self.stale.status.allows_cleanup and self.stale.cleanup_direction.changes_code):
            return None
        return PatchGenerator(self.intel.snapshot).generate(
            self.flag_name, self.stale.cleanup_direction, inline_value=self.stale.inline_value)

    def plan(self, llm: LLMProvider | None, patch: CleanupPatch | None) -> CleanupPlan:
        return CleanupPlanner(llm).plan(
            analysis=self.analysis, stale=self.stale, patch=patch,
            lifecycle_state=self.lifecycle.state if self.lifecycle else None)

    def verdict(self, llm: LLMProvider | None, experiments: list[ExperimentStatusInput] | None = None) -> FlagVerdict:
        return assess_flag(config=self.config, analysis=self.analysis, stale=self.stale, experiments=experiments,
                           llm=llm, policy=self.policy, now=self.now)
