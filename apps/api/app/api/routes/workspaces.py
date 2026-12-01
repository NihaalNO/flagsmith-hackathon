from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.context import CurrentUser
from app.core.config import settings
from app.core.database import get_db
from app.schemas.workspace import WorkspaceList
from app.services.github import GitHubClientFactory, get_github_client_factory
from app.services.workspaces import discover_workspaces, memberships

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


@router.get("", response_model=WorkspaceList)
def list_workspaces(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db),
                    make_client: GitHubClientFactory = Depends(get_github_client_factory)):
    """Your workspaces, re-checked against GitHub: one per account/org with the app installed
    that you own or belong to. Empty list -> send the user to `install_url`."""
    with make_client() as gh:
        warnings = discover_workspaces(db, user, gh)
    db.commit()
    rows = db.execute(memberships(user)).all()
    return {"workspaces": [{"id": w.id, "name": w.name, "github_account_login": w.github_account_login,
                            "github_account_type": w.github_account_type, "role": role} for w, role in rows],
            "install_url": settings.github_install_url, "warnings": warnings}
