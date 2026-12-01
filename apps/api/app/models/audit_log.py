from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import TenantScoped
from app.models.base import new_id, utc_now


class AuditAction(StrEnum):
    """Everything FlagPilot records. The web app describes each one (apps/web/src/lib/audit.ts)."""

    EXPERIMENT_CONCLUDED = "experiment.concluded"
    EXPERIMENT_CREATED = "experiment.created"
    EXPERIMENT_DELETED = "experiment.deleted"
    EXPERIMENT_KEY_ROTATED = "experiment.key_rotated"
    EXPERIMENT_PROPOSED = "experiment.proposed"
    EXPERIMENT_STARTED = "experiment.started"
    EXPERIMENT_STOPPED = "experiment.stopped"
    EXPERIMENT_UPDATED = "experiment.updated"
    FLAG_ANALYZED = "flag.analyzed"
    FLAG_CREATED = "flag.created"
    FLAG_DELETED = "flag.deleted"
    FLAG_IMPORTED = "flag.imported"
    FLAG_LIFECYCLE_CHANGED = "flag.lifecycle_changed"
    FLAG_LINKED_TO_FLAGSMITH = "flag.linked_to_flagsmith"
    FLAG_SYNCED = "flag.synced"
    FLAG_UPDATED = "flag.updated"
    FLAGSMITH_PROJECT_CREATED = "flagsmith.project_created"
    GITHUB_SYNCED = "github.synced"
    INTEGRATION_CONNECTED = "integration.connected"
    INTEGRATION_CREATED = "integration.created"
    INTEGRATION_DELETED = "integration.deleted"
    INTEGRATION_ERROR = "integration.error"
    INTEGRATION_SYNCED = "integration.synced"
    INTEGRATION_UPDATED = "integration.updated"
    REPOSITORY_CREATED = "repository.created"
    REPOSITORY_DELETED = "repository.deleted"
    REPOSITORY_FLAGSMITH_PROJECT_LINKED = "repository.flagsmith_project_linked"
    REPOSITORY_SCANNED = "repository.scanned"


class AuditLog(TenantScoped, Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    action: Mapped[str] = mapped_column(String(100))  # e.g. "flag.created"
    resource_type: Mapped[str] = mapped_column(String(100), index=True)
    resource_id: Mapped[str | None] = mapped_column(String(100), index=True)
    actor: Mapped[str | None] = mapped_column(String(255))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
