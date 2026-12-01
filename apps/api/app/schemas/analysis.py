from datetime import datetime

from lifecycle_engine import Activity, FlagVerdict, StaleStatus, Usefulness
from pydantic import ConfigDict, Field
from app.schemas.base import ApiModel


class AnalysisRepository(ApiModel):
    full_name: str
    commit_sha: str


class FlagAnalysisSummary(ApiModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    flag_id: str
    engine_version: str
    stale_status: StaleStatus
    stale_confidence: float
    cleanup_direction: str
    suggested_state: str = Field(description="Lifecycle state the engine suggests. A recommendation only; never applied.")
    recommended_action: str
    confirmed_references: int
    potential_references: int
    dynamic_references: int
    llm_status: str
    activity: Activity | None = Field(default=None, description="null for analyses older than verdicts")
    usefulness: Usefulness | None = None
    verdict_confidence: float | None = None
    created_by: str | None
    created_at: datetime


class FlagAnalysisResponse(FlagAnalysisSummary):
    repositories: list[AnalysisRepository]
    verdict: FlagVerdict | None = Field(description="Is the flag active, and is it still useful (null for older analyses)")
    data_notes: list[str] = Field(description="What the evidence is based on, and what is approximated or missing")
    result: dict = Field(description=(
        "Full engine output: analysis, stale_finding, lifecycle_evaluation, cleanup_plan, patch, "
        "flag_configuration, scan_errors. Field guide: services/lifecycle-engine/docs/api-contract.md"))


class AnalyzeRequest(ApiModel):
    use_llm: bool = Field(default=True, description="Use the configured LLM provider for the plan narrative, if any.")


class FlagEnvironmentStateResponse(ApiModel):
    model_config = ConfigDict(from_attributes=True)

    flagsmith_environment_id: int
    environment_name: str
    is_production: bool = Field(default=False, description="Name matches PRODUCTION_ENVIRONMENT_NAMES")
    enabled: bool
    value: object | None = None
    segment_overrides: int
    identity_overrides: int | None = Field(description="None when Flagsmith doesn't report it (Edge projects)")
    percentage_allocation: float | None = Field(description="Multivariate split; None = no split")
    last_modified_at: datetime | None
    synced_at: datetime


class FlagVerdictSummary(ApiModel):
    """The verdict columns of a FlagAnalysis row."""

    model_config = ConfigDict(from_attributes=True)

    flag_id: str
    analysis_id: str = Field(validation_alias="id")
    activity: Activity | None
    usefulness: Usefulness | None
    confidence: float | None = Field(validation_alias="verdict_confidence")
    stale_status: StaleStatus
    analyzed_at: datetime = Field(validation_alias="created_at")
