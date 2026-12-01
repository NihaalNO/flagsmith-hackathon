from datetime import datetime

from pydantic import ConfigDict
from app.schemas.base import ApiModel


class InstallUrl(ApiModel):
    url: str


class GitHubSyncResult(ApiModel):
    repositories_added: int
    repositories_updated: int
    repositories: list[str]
    projects_created: list[str] = []
    projects_linked: list[str] = []
    project_errors: list[str] = []


class FlagScanCount(ApiModel):
    flag: str
    references: int


class ScanResponse(ApiModel):
    repository: str
    commit_sha: str
    files_scanned: int
    references: int
    flags: list[FlagScanCount]


class FlagReferenceResponse(ApiModel):
    id: str
    repository_id: str
    repository: str
    path: str
    line: int
    snippet: str
    commit_sha: str | None
    url: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_row(cls, ref, repository_full_name: str) -> "FlagReferenceResponse":
        """A stored FlagReference with its repository's name and a link to the line on GitHub."""
        url = (f"https://github.com/{repository_full_name}/blob/{ref.commit_sha}/{ref.path}#L{ref.line}"
               if ref.commit_sha else None)
        return cls(id=ref.id, repository_id=ref.repository_id, repository=repository_full_name, path=ref.path,
                   line=ref.line, snippet=ref.snippet, commit_sha=ref.commit_sha, url=url, created_at=ref.created_at)
