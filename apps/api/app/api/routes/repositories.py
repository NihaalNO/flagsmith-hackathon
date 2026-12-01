from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import get_or_404
from app.models.repository import Repository
from app.schemas.repository import (
    RepositoryCreate,
    RepositoryProjectLink,
    RepositoryProjectLinkResult,
    RepositoryResponse,
)
from app.services import repositories
from app.services.flagsmith import ClientFactory, get_flagsmith_client_factory

router = APIRouter(prefix="/repositories", tags=["Repositories"])


@router.get("", response_model=list[RepositoryResponse])
def list_repositories(db: Session = Depends(get_db)):
    return db.scalars(select(Repository).order_by(Repository.full_name)).all()


@router.get("/{repo_id}", response_model=RepositoryResponse)
def get_repository(repo_id: str, db: Session = Depends(get_db)):
    return get_or_404(db, Repository, repo_id, "Repository")


@router.post("", response_model=RepositoryResponse, status_code=201)
def create_repository(payload: RepositoryCreate, db: Session = Depends(get_db)):
    repo = repositories.register(db, **payload.model_dump())
    db.commit()
    db.refresh(repo)
    return repo


@router.delete("/{repo_id}", status_code=204)
def delete_repository(repo_id: str, db: Session = Depends(get_db)):
    repositories.remove(db, get_or_404(db, Repository, repo_id, "Repository"))
    db.commit()


@router.put("/{repo_id}/flagsmith-project", response_model=RepositoryProjectLinkResult)
def link_flagsmith_project(repo_id: str, payload: RepositoryProjectLink, db: Session = Depends(get_db),
                           make_client: ClientFactory = Depends(get_flagsmith_client_factory)):
    """Link the repository to an existing Flagsmith project (the one holding its flags), then
    sync that project so its flags are matched by scans and analyses."""
    repo = get_or_404(db, Repository, repo_id, "Repository")
    return repositories.link_project(db, repo, payload.flagsmith_project_id, payload.integration_id, make_client)
