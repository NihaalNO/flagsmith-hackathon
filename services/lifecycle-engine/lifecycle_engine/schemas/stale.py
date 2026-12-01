"""Module 4 — stale flag detection schemas."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import Field

from .common import EngineModel, EvidenceDirection, utcnow
from .flags import FlagPurpose
from .lifecycle import LifecycleState


class StaleStatus(str, Enum):
    """Declaration order is the severity order (`rank`): later members recommend more cleanup.
    Blockers cap a finding at the lowest-ranked status they allow."""

    NOT_STALE = "not_stale"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    POTENTIALLY_STALE = "potentially_stale"
    READY_FOR_CLEANUP = "ready_for_cleanup"
    SAFE_TO_RETIRE = "safe_to_retire"

    @property
    def rank(self) -> int:
        return list(StaleStatus).index(self)

    @property
    def allows_cleanup(self) -> bool:
        """The assessment says the flag can go: a cleanup may be planned and patched."""
        return self in (StaleStatus.READY_FOR_CLEANUP, StaleStatus.SAFE_TO_RETIRE)


class CleanupDirection(str, Enum):
    KEEP_ENABLED_PATH = "keep_enabled_path"
    KEEP_DISABLED_PATH = "keep_disabled_path"
    INLINE_VALUE = "inline_value"
    ARCHIVE_ONLY = "archive_only"   # no code references; cleanup is a Flagsmith archive (after approval)
    UNDETERMINED = "undetermined"

    @classmethod
    def keeping(cls, enabled: bool) -> "CleanupDirection":
        """The direction that keeps the code path of the given flag state."""
        return cls.KEEP_ENABLED_PATH if enabled else cls.KEEP_DISABLED_PATH

    @property
    def kept_state(self) -> bool | None:
        """The flag state whose code path survives cleanup (None unless a path is kept)."""
        return {CleanupDirection.KEEP_ENABLED_PATH: True, CleanupDirection.KEEP_DISABLED_PATH: False}.get(self)

    @property
    def changes_code(self) -> bool:
        """A direction that removes code (undetermined and archive-only change none)."""
        return self not in (CleanupDirection.UNDETERMINED, CleanupDirection.ARCHIVE_ONLY)


class StaleSignal(str, Enum):
    """What a piece of stale evidence (or missing evidence) is about. The stale detector
    writes these and the verdict looks them up, so both name signals the same way."""

    FLAG_CONFIGURATION = "flag_configuration"
    FLAG_AGE = "flag_age"
    LONG_LIVED_TAG = "long_lived_tag"
    PRODUCTION_STATE = "production_state"
    PRODUCTION_TARGETING = "production_targeting"
    ENVIRONMENTS_AGREE = "environments_agree"
    CONFIG_STABILITY = "config_stability"
    OWNERSHIP = "ownership"
    OWNER_CONFIRMATION = "owner_confirmation"
    ARCHIVED = "archived"
    CODE_SCAN = "code_scan"
    CODE_REFERENCE_COUNT = "code_reference_count"
    DYNAMIC_REFERENCE_REVIEW = "dynamic_reference_review"
    CONSUMER_COVERAGE = "consumer_coverage"
    EVALUATION_ACTIVITY = "evaluation_activity"
    LIFECYCLE_STATE = "lifecycle_state"


class BlockerKind(str, Enum):
    RECENT_CONFIG_CHANGE = "recent_config_change"
    POTENTIAL_REFERENCES = "potential_references"
    DYNAMIC_REFERENCES = "dynamic_references"
    EXTERNAL_CONSUMERS = "external_consumers"
    UNSCANNED_CONSUMER_ACTIVITY = "unscanned_consumer_activity"
    UNDETERMINED_DIRECTION = "undetermined_direction"


class EvidenceItem(EngineModel):
    """A single verifiable observation used to justify a stale assessment."""

    id: str
    kind: StaleSignal
    source: str = Field(description="Where the observation came from: 'code_scan', 'flagsmith', 'owner', 'verification'...")
    description: str
    direction: EvidenceDirection = EvidenceDirection.NEUTRAL
    weight: float = Field(default=0.0, description="Contribution to the conclusion; sign follows direction.")
    value: str | int | float | bool | None = None
    observed_at: datetime | None = None


class MissingEvidence(EngineModel):
    kind: StaleSignal
    description: str
    blocks: list[StaleStatus] = Field(default_factory=list, description="Conclusions this missing evidence prevents.")


class StaleWeights(EngineModel):
    """Weight of each stale signal in the net evidence score. One field per signal, so a
    misspelt or missing weight is a validation error rather than a silent 0."""

    age: float = 0.1
    young: float = 0.4
    uniform_production: float = 0.25
    production_targeting: float = Field(default=0.6, description="Production serves different values (overrides, split).")
    production_environments_disagree: float = 0.6
    long_lived_tag: float = 0.6
    owner_long_lived_purpose: float = 0.6
    owner_still_needed: float = 0.6
    environments_agree: float = 0.1
    config_stable: float = 0.15
    config_recently_changed: float = 0.35
    owner_not_needed: float = 0.3
    lifecycle_released: float = 0.1
    lifecycle_active: float = 0.3
    evaluated_by_unscanned_consumer: float = 0.4
    zero_references: float = 0.05


class StalePolicy(EngineModel):
    id: str = "default"
    version: str = "1"
    min_age_days: int = Field(default=30, ge=0, description="Younger flags are not considered stale. Age is never proof by itself.")
    stable_config_days: int = Field(default=14, ge=0, description="Production config must be unchanged this long.")
    activity_window_days: int = Field(default=30, ge=1)
    potential_threshold: float = Field(default=0.3, description="Net evidence score needed for POTENTIALLY_STALE.")
    require_owner_confirmation: bool = Field(default=True, description="READY_FOR_CLEANUP requires an owner statement.")
    long_lived_tags: list[str] = Field(default_factory=lambda: ["permanent", "kill-switch", "ops", "permission", "remote-config"])
    long_lived_purposes: list[FlagPurpose] = Field(
        default_factory=lambda: [FlagPurpose.OPS_KILL_SWITCH, FlagPurpose.PERMISSION, FlagPurpose.REMOTE_CONFIG],
        description="Purposes expected to live indefinitely; never treated as stale by age.")
    weights: StaleWeights = Field(default_factory=StaleWeights)

    def long_lived_tags_in(self, tags: list[str]) -> set[str]:
        """The given flag tags that mark a flag as long-lived (case-insensitive, lower-cased)."""
        return {t.lower() for t in tags} & {t.lower() for t in self.long_lived_tags}


class Blocker(EngineModel):
    kind: BlockerKind
    description: str
    caps_status_at: StaleStatus


class StaleFlagFinding(EngineModel):
    id: str
    flag_id: str
    flag_name: str
    status: StaleStatus
    confidence: float = Field(ge=0, le=1)
    score: float = Field(description="Net weighted evidence score (supports minus opposes).")
    cleanup_direction: CleanupDirection
    inline_value: str | int | float | bool | None = None
    lifecycle_state: LifecycleState | None = None
    evidence: list[EvidenceItem] = Field(default_factory=list)
    missing_evidence: list[MissingEvidence] = Field(default_factory=list)
    blockers: list[Blocker] = Field(default_factory=list)
    uncertainty: list[str] = Field(default_factory=list)
    recommended_next_action: str
    requires_human_decision: Literal[True] = Field(
        default=True, description="Always true: a finding is a recommendation, never a deletion decision.")
    policy_id: str
    policy_version: str
    evaluated_at: datetime = Field(default_factory=utcnow)

    def evidence_ids(self, signal: StaleSignal) -> list[str]:
        """Ids of the evidence items about `signal`."""
        return [e.id for e in self.evidence if e.kind == signal]
