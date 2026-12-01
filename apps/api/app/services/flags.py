"""Flags FlagPilot creates and changes. Every new flag (from the board or from a launched
experiment) goes through `add`, so the name rule and the audit entry are the same for both.
Flags imported by the Flagsmith sync mirror Flagsmith and are recorded separately."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, DomainError, Invalid, get_or_404
from app.core.lifecycle import ALLOWED_TRANSITIONS, LifecycleStatus, can_transition
from app.models.base import utc_now
from app.models.flag import Flag
from app.models.integration import Integration
from app.models.repository import Repository
from app.services import audit, integrations
from app.services.flagsmith import ClientFactory


def ensure_name_free(db: Session, name: str, project_id: int | None) -> None:
    """Flag names are unique per Flagsmith project, and among flags that have no project."""
    same = select(Flag).where(Flag.name == name)
    same = same.where(Flag.flagsmith_project_id == project_id) if project_id is not None \
        else same.where(Flag.flagsmith_project_id.is_(None))
    if db.scalar(same):
        raise Conflict(f"A flag named '{name}' already exists in this project")


def add(db: Session, *, name: str, flagsmith_project_id: int | None = None, **fields) -> Flag:
    """Add a flag (its Flagsmith feature, if any, already exists). The caller commits."""
    ensure_name_free(db, name, flagsmith_project_id)
    flag = Flag(name=name, flagsmith_project_id=flagsmith_project_id, **fields)
    db.add(flag)
    db.flush()
    audit.record(db, "flag.created", "flag", flag.id, {"name": flag.name, "flagsmith_id": flag.flagsmith_id,
                                                         "flagsmith_project_id": flagsmith_project_id})
    return flag


def _flagsmith_target(db: Session, repository_id: str | None,
                      integration_id: str | None) -> tuple[Integration | None, int | None, str | None]:
    """Where a new flag goes in Flagsmith: (connection, project, project name), or nothing."""
    if repository_id:
        repo = get_or_404(db, Repository, repository_id, "Repository")
        if repo.flagsmith_project_id is None:
            raise DomainError(f"{repo.full_name} has no Flagsmith project; choose one on the Repositories page")
        return integrations.flagsmith_for_repository(db, repo), repo.flagsmith_project_id, repo.full_name
    if integration_id:
        integration = integrations.flagsmith(db, integration_id)
        project_id = (integration.config or {}).get("project_id")
        if project_id is None:
            raise DomainError("Integration has no config.project_id")
        return integration, int(project_id), None
    return None, None, None


def create(db: Session, make_client: ClientFactory, *, name: str, description: str | None, enabled: bool,
           repository_id: str | None = None, integration_id: str | None = None, **fields) -> Flag:
    """A new flag. With a repository or a Flagsmith connection the feature is created in
    Flagsmith first (the source of truth) and stored only if that succeeds."""
    integration, project_id, project_name = _flagsmith_target(db, repository_id, integration_id)
    ensure_name_free(db, name, project_id)
    if integration is not None:
        with make_client(integration) as client:
            feature = client.create_feature(project_id, name, description, enabled)
        fields.update(integration_id=integration.id, flagsmith_id=str(feature["id"]))
    if project_name and not fields.get("project_name"):
        fields["project_name"] = project_name
    return add(db, name=name, description=description, enabled=enabled, flagsmith_project_id=project_id, **fields)


def update(db: Session, flag: Flag, changes: dict) -> None:
    for field, value in changes.items():
        setattr(flag, field, value)
    if changes:
        audit.record(db, "flag.updated", "flag", flag.id, {"changes": changes})


def move(db: Session, flag: Flag, target: LifecycleStatus, reason: str | None) -> None:
    """Move a flag to another lifecycle stage (one of the board's allowed moves)."""
    current = flag.lifecycle_status
    if not can_transition(current, target):
        allowed = sorted(ALLOWED_TRANSITIONS[LifecycleStatus(current)])
        raise Invalid(f"Cannot move flag from '{current}' to '{target}'. Allowed: {allowed}")
    flag.lifecycle_status, flag.lifecycle_changed_at = target, utc_now()
    audit.record(db, "flag.lifecycle_changed", "flag", flag.id, {"from": current, "to": target, "reason": reason})


def delete(db: Session, flag: Flag) -> None:
    audit.record(db, "flag.deleted", "flag", flag.id, {"name": flag.name})
    db.delete(flag)
