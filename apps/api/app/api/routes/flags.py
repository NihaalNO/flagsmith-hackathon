from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.errors import get_or_404
from app.core.lifecycle import ALLOWED_TRANSITIONS, LifecycleStatus, is_forward, rank
from app.models.flag import Flag
from app.models.flag_reference import FlagReference
from app.models.repository import Repository
from app.schemas.analysis import FlagEnvironmentStateResponse
from app.schemas.flag import FlagCreate, FlagResponse, FlagUpdate, LifecycleMove, LifecycleTransition
from app.schemas.github import FlagReferenceResponse
from app.services import analysis, flags
from app.services.flagsmith import ClientFactory, get_flagsmith_client_factory

router = APIRouter(prefix="/flags", tags=["Flags"])


def _saved(db: Session, flag: Flag) -> Flag:
    db.commit()
    db.refresh(flag)
    return flag


@router.get("", response_model=list[FlagResponse])
def list_flags(
    status: LifecycleStatus | None = Query(default=None, description="Filter by lifecycle status"),
    db: Session = Depends(get_db),
):
    stmt = select(Flag).order_by(Flag.created_at.desc())
    if status:
        stmt = stmt.where(Flag.lifecycle_status == status.value)
    return db.scalars(stmt).all()


# Declared before /{flag_id}, which would otherwise capture "lifecycle".
@router.get("/lifecycle/transitions", response_model=dict[LifecycleStatus, list[LifecycleMove]])
def lifecycle_transitions():
    """Allowed lifecycle moves from each stage, so the frontend shows only valid options."""
    return {k: [{"to": t, "forward": is_forward(k, t)} for t in sorted(v, key=rank)]
            for k, v in ALLOWED_TRANSITIONS.items()}


@router.get("/{flag_id}", response_model=FlagResponse)
def get_flag(flag_id: str, db: Session = Depends(get_db)):
    return get_or_404(db, Flag, flag_id, "Flag")


@router.post("", response_model=FlagResponse, status_code=201)
def create_flag(payload: FlagCreate, db: Session = Depends(get_db),
                make_client: ClientFactory = Depends(get_flagsmith_client_factory)):
    """Create a flag. With `repository_id` or `integration_id` the feature is created in
    Flagsmith first (the source of truth) and stored only if that succeeds."""
    return _saved(db, flags.create(db, make_client, **payload.model_dump()))


@router.patch("/{flag_id}", response_model=FlagResponse)
def update_flag(flag_id: str, payload: FlagUpdate, db: Session = Depends(get_db)):
    flag = get_or_404(db, Flag, flag_id, "Flag")
    flags.update(db, flag, payload.model_dump(exclude_unset=True))
    return _saved(db, flag)


@router.post("/{flag_id}/lifecycle", response_model=FlagResponse)
def transition_lifecycle(flag_id: str, payload: LifecycleTransition, db: Session = Depends(get_db)):
    flag = get_or_404(db, Flag, flag_id, "Flag")
    flags.move(db, flag, payload.status, payload.reason)
    return _saved(db, flag)


@router.delete("/{flag_id}", status_code=204)
def delete_flag(flag_id: str, db: Session = Depends(get_db)):
    flags.delete(db, get_or_404(db, Flag, flag_id, "Flag"))
    db.commit()


@router.get("/{flag_id}/references", response_model=list[FlagReferenceResponse])
def flag_references(flag_id: str, db: Session = Depends(get_db)):
    """Where this flag appears in code, from the latest scan of each repository."""
    get_or_404(db, Flag, flag_id, "Flag")
    rows = db.execute(
        select(FlagReference, Repository.full_name)
        .join(Repository, Repository.id == FlagReference.repository_id)
        .where(FlagReference.flag_id == flag_id)
        .order_by(Repository.full_name, FlagReference.path, FlagReference.line)
    ).all()
    return [FlagReferenceResponse.from_row(ref, full_name) for ref, full_name in rows]


@router.get("/{flag_id}/environments", response_model=list[FlagEnvironmentStateResponse],
            summary="The flag's state in every Flagsmith environment (as of the last sync)")
def flag_environments(flag_id: str, db: Session = Depends(get_db)):
    get_or_404(db, Flag, flag_id, "Flag")
    return [FlagEnvironmentStateResponse.model_validate(st).model_copy(
                update={"is_production": settings.is_production(st.environment_name)})
            for st in analysis.environment_states(db, flag_id)]
