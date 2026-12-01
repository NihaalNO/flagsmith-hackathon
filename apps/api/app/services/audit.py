from sqlalchemy.orm import Session

from app.core.context import current_actor
from app.models.audit_log import AuditAction, AuditLog


def record(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict | None = None,
) -> AuditLog:
    """Add an audit entry to the current transaction (caller commits)."""
    entry = AuditLog(
        action=AuditAction(action),  # an unlisted action is a bug: add it to AuditAction (and the web app)
        resource_type=resource_type,
        resource_id=resource_id,
        actor=current_actor.get(),
        details=details or {},
    )
    db.add(entry)
    return entry
