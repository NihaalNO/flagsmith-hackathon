from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_workspace
from app.core.config import settings
from app.core.database import get_db
from app.core.errors import Unavailable, get_or_404
from app.models.repository import Repository
from app.models.workspace import Workspace
from app.schemas.github import GitHubSyncResult, InstallUrl, ScanResponse
from app.services import repositories
from app.services.flagsmith import ClientFactory, get_flagsmith_client_factory
from app.services.github import GitHubClientFactory, get_github_client_factory

router = APIRouter(tags=["GitHub"])


@router.get("/github/install-url", response_model=InstallUrl)
def install_url():
    """Where to send a user to install the FlagPilot GitHub App on their repos."""
    if not settings.github_install_url:
        raise Unavailable("GitHub App is not configured")
    return {"url": settings.github_install_url}


@router.post("/github/sync", response_model=GitHubSyncResult)
def sync_github(ws: Workspace = Depends(get_workspace), db: Session = Depends(get_db),
                make_client: GitHubClientFactory = Depends(get_github_client_factory),
                make_flagsmith: ClientFactory = Depends(get_flagsmith_client_factory)):
    """Import every repo the GitHub App is installed on, giving each its own Flagsmith project."""
    result = repositories.sync_from_github(db, ws, make_client, make_flagsmith)
    db.commit()
    return result


@router.post("/repositories/{repo_id}/scan", response_model=ScanResponse)
def scan_repository(repo_id: str, db: Session = Depends(get_db),
                    make_client: GitHubClientFactory = Depends(get_github_client_factory)):
    """Download the default branch and record every place each flag's name appears."""
    repo = get_or_404(db, Repository, repo_id, "Repository")
    with make_client() as gh:
        result = repositories.scan(db, repo, gh)
    db.commit()
    return result
