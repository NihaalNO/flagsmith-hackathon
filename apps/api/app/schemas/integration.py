from datetime import datetime

from pydantic import ConfigDict, Field

from app.models.integration import IntegrationStatus, Provider
from app.schemas.base import ApiModel




class IntegrationConfig(ApiModel):
    """Non-secret settings. Never put tokens here; use `api_token`."""

    base_url: str | None = Field(default=None, description="Self-hosted API URL, e.g. https://flags.acme.com/api/v1")
    project_id: int | None = Field(default=None, description="Flagsmith project to sync")
    environment_key: str | None = Field(default=None, description="Flagsmith environment api_key whose on/off state is mirrored")
    environment_name: str | None = Field(default=None, description="Environment mirrored for other projects (default Development)")
    organisation_id: int | None = Field(default=None, description="Organisation new projects are created in (default: the key's first)")

    model_config = ConfigDict(extra="allow")


class IntegrationCreate(ApiModel):
    provider: Provider
    name: str = Field(min_length=1, max_length=255)
    config: IntegrationConfig = Field(default_factory=IntegrationConfig)
    api_token: str | None = Field(default=None, min_length=1, description="Write-only; stored encrypted")


class IntegrationUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    config: IntegrationConfig | None = None
    api_token: str | None = Field(default=None, min_length=1, description="Write-only; replaces stored key")


class IntegrationResponse(ApiModel):
    id: str
    provider: Provider
    name: str
    status: IntegrationStatus
    status_detail: str | None
    config: dict
    has_secret: bool
    is_default: bool = Field(default=False, description="The Flagsmith connection the workspace uses by default "
                                                        "(new projects, flags of unlinked repositories)")
    last_synced_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConnectionTestResult(ApiModel):
    ok: bool
    detail: str
    organisations: list[str] = []


class FlagsmithProject(ApiModel):
    id: int
    name: str
    organisation: int | None = None


class FlagsmithEnvironment(ApiModel):
    id: int
    name: str
    api_key: str


class SyncResult(ApiModel):
    projects: list[str] = Field(default=[], description="Flagsmith projects that were synced")
    created: int
    linked: int
    updated: int
    unchanged: int
    conflicts: list[str] = Field(description="Flagsmith features whose name is taken by a different linked flag")
    missing_in_flagsmith: list[str] = Field(description="Linked flags whose feature no longer exists in Flagsmith")
    environment_states: int = Field(default=0, description="Per-environment flag states recorded (for the lifecycle engine)")
    warnings: list[str] = Field(default=[], description="Parts of the sync that were skipped, e.g. missing permissions")
