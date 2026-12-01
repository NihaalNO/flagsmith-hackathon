from datetime import datetime

from pydantic import ConfigDict, Field

from app.schemas.integration import SyncResult
from app.schemas.base import ApiModel


class RepositoryCreate(ApiModel):
    full_name: str = Field(min_length=3, max_length=255, pattern=r"^[\w.-]+/[\w.-]+$",
                           examples=["acme/web-app"])
    default_branch: str = Field(default="main", min_length=1, max_length=100)
    github_repo_id: str | None = None


class RepositoryResponse(ApiModel):
    id: str
    github_repo_id: str | None
    name: str
    full_name: str
    default_branch: str
    installation_id: str | None
    last_scanned_at: datetime | None
    last_scan_sha: str | None
    flagsmith_project_id: int | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RepositoryProjectLink(ApiModel):
    flagsmith_project_id: int = Field(description="Existing Flagsmith project that holds this repository's flags")
    integration_id: str | None = Field(
        default=None, description="Flagsmith integration to use (defaults to the repo's, then the workspace's)")


class RepositoryProjectLinkResult(ApiModel):
    repository: RepositoryResponse
    flagsmith_project_name: str
    sync: SyncResult | None = Field(description="The Flagsmith sync that followed the link")
    sync_error: str | None = None
