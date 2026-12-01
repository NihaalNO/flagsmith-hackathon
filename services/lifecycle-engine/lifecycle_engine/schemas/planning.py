"""Module 5 — cleanup plan schemas."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import Field, model_validator

from .common import EngineModel, EvidenceDirection, SourceSpan, utcnow
from .lifecycle import ApprovalRole, LifecycleState
from .stale import CleanupDirection, MissingEvidence, StaleSignal, StaleStatus


class RecommendedAction(str, Enum):
    NO_ACTION = "no_action"
    GATHER_EVIDENCE = "gather_evidence"
    REQUEST_OWNER_REVIEW = "request_owner_review"
    PREPARE_CLEANUP_PATCH = "prepare_cleanup_patch"
    REQUEST_ARCHIVE_APPROVAL = "request_archive_approval"


class StatementType(str, Enum):
    FACT = "fact"                  # must cite evidence
    HYPOTHESIS = "hypothesis"      # inference from evidence, may be wrong
    RECOMMENDATION = "recommendation"


class ReasonedStatement(EngineModel):
    type: StatementType
    text: str
    evidence_ids: list[str] = Field(default_factory=list)


class EvidenceRefKind(str, Enum):
    CODE_REFERENCE = "code_reference"
    DYNAMIC_REFERENCE = "dynamic_reference"
    BRANCH = "branch"
    RELATED_SYMBOL = "related_symbol"
    RELATED_TEST = "related_test"
    ANALYSIS_FINDING = "analysis_finding"
    STALE_SIGNAL = "stale_signal"        # one item of the stale assessment (see `signal`, `direction`)
    BLOCKER = "blocker"
    MISSING_EVIDENCE = "missing_evidence"
    PATCH_EDIT = "patch_edit"
    MANUAL_STEP = "manual_step"


class EvidenceRef(EngineModel):
    """One citable fact of an evidence packet. Structured fields carry what the planner and
    the LLM need (what kind of fact, which stale signal, for or against); `summary` is prose."""

    id: str
    kind: EvidenceRefKind
    summary: str
    location: SourceSpan | None = None
    signal: StaleSignal | None = Field(default=None, description="For stale_signal evidence: what it is about.")
    direction: EvidenceDirection | None = Field(default=None, description="For stale_signal evidence: for or against staleness.")
    is_hypothesis: bool = Field(default=False, description="For analysis findings that depend on assumptions.")

    @model_validator(mode="before")
    @classmethod
    def _accept_legacy_encoding(cls, data):
        """Evidence stored before these fields existed encoded them in text ('stale:<signal>'
        kinds, '[supports] ' / '[hypothesis] ' summary prefixes). Read it into the fields."""
        if not isinstance(data, dict) or not isinstance(data.get("kind"), str):
            return data
        data = dict(data)
        summary = data.get("summary") or ""
        if data["kind"].startswith("stale:"):
            data["signal"] = data["kind"].removeprefix("stale:")
            data["kind"] = EvidenceRefKind.STALE_SIGNAL.value
            head, sep, rest = summary.partition("] ")
            if sep and head.startswith("[") and head[1:] in {d.value for d in EvidenceDirection}:
                data["direction"], data["summary"] = head[1:], rest
        elif data["kind"] == EvidenceRefKind.ANALYSIS_FINDING.value and summary.startswith("[hypothesis] "):
            data["is_hypothesis"], data["summary"] = True, summary.removeprefix("[hypothesis] ")
        return data

    def for_llm(self) -> dict:
        """The JSON the LLM sees: only the fields that say something about this fact."""
        return self.model_dump(mode="json", exclude_none=True, exclude_defaults=True)


class ProposedChange(EngineModel):
    id: str
    repository: str
    file_path: str
    line: int
    reference_id: str | None = None
    change_kind: str = Field(description="EditKind value, or 'manual'.")
    description: str


class RiskLevel(str, Enum):
    """Declaration order is the severity order (`rank`)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def rank(self) -> int:
        return list(RiskLevel).index(self)


class RiskItem(EngineModel):
    level: RiskLevel
    description: str
    evidence_ids: list[str] = Field(default_factory=list)
    mitigation: str | None = None


class RiskAssessment(EngineModel):
    overall: RiskLevel
    items: list[RiskItem] = Field(default_factory=list)


class VerificationRequirement(EngineModel):
    kind: Literal["tests", "static_check", "rescan", "manual_review"]
    description: str
    repository: str | None = None
    target: str | None = None


class LLMStatus(str, Enum):
    NOT_CONFIGURED = "not_configured"
    USED = "used"
    UNAVAILABLE = "unavailable"
    REJECTED_INVALID_OUTPUT = "rejected_invalid_output"


class LLMUsage(EngineModel):
    status: LLMStatus
    provider: str | None = None
    model: str | None = None
    validation_errors: list[str] = Field(default_factory=list)
    error: str | None = None


class CleanupPlan(EngineModel):
    id: str
    flag_id: str
    flag_name: str
    lifecycle_state: LifecycleState | None
    stale_status: StaleStatus
    cleanup_direction: CleanupDirection
    recommended_action: RecommendedAction
    reasoning_summary: str
    statements: list[ReasonedStatement] = Field(default_factory=list)
    evidence: list[EvidenceRef] = Field(default_factory=list, description="Everything statements may cite.")
    affected_files: list[str] = Field(default_factory=list, description="'repository:path' entries.")
    obsolete_code_paths: list[str] = Field(default_factory=list)
    proposed_changes: list[ProposedChange] = Field(default_factory=list)
    patch_id: str | None = None
    patch_rationale: str | None = None
    risk: RiskAssessment
    confidence: float = Field(ge=0, le=1)
    missing_evidence: list[MissingEvidence] = Field(default_factory=list)
    required_approvals: list[ApprovalRole] = Field(default_factory=list)
    verification_requirements: list[VerificationRequirement] = Field(default_factory=list)
    llm: LLMUsage
    is_recommendation: Literal[True] = True
    created_at: datetime = Field(default_factory=utcnow)


# --- The only structures an LLM is allowed to return ------------------------------

class LLMRisk(EngineModel):
    level: RiskLevel
    description: str
    evidence_ids: list[str]
    mitigation: str | None = None


class LLMNarrative(EngineModel):
    """Explanation the LLM may contribute (used for verdicts). It cannot add facts, files or states."""

    reasoning_summary: str
    statements: list[ReasonedStatement]


class LLMPlanNarrative(LLMNarrative):
    """Narrative the LLM may contribute to a cleanup plan. It cannot add changes, files or states."""

    risks: list[LLMRisk] = Field(default_factory=list)
    patch_rationale: str | None = None
