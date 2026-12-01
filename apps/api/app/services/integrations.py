"""Integrations (connections to Flagsmith and GitHub) of the current workspace."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError, NotFound
from app.core.security import encrypt_secret
from app.models.integration import Integration, IntegrationStatus, Provider
from app.models.repository import Repository
from app.services import audit
from app.services.flagsmith import ClientFactory, FlagsmithClient, FlagsmithError


def flagsmith(db: Session, integration_id: str | None = None) -> Integration:
    """The Flagsmith connection with this id, or (with no id) the workspace's default one:
    the oldest connection that has an API key."""
    if integration_id is not None:
        integration = db.get(Integration, integration_id)
        if integration is None or integration.provider != Provider.FLAGSMITH:
            raise NotFound("Flagsmith integration not found")
        return integration
    integration = default_flagsmith(db)
    if integration is None:
        raise DomainError("No Flagsmith integration with an API key; add one on the Connections page")
    return integration


def default_flagsmith(db: Session) -> Integration | None:
    """The workspace's default Flagsmith connection: the oldest one that has an API key."""
    return db.scalar(select(Integration).where(Integration.provider == Provider.FLAGSMITH,
                                               Integration.encrypted_secret.is_not(None))
                     .order_by(Integration.created_at))


def flagsmith_for_repository(db: Session, repo: Repository) -> Integration:
    """The connection that linked the repository's project, else the workspace's default one."""
    linked = db.get(Integration, repo.flagsmith_integration_id) if repo.flagsmith_integration_id else None
    return linked or flagsmith(db)


def create(db: Session, *, provider: Provider, name: str, config: dict, api_token: str | None) -> Integration:
    integration = Integration(provider=provider, name=name, config=config,
                              encrypted_secret=encrypt_secret(api_token) if api_token else None)
    db.add(integration)
    db.flush()
    audit.record(db, "integration.created", "integration", integration.id,
                 {"provider": provider, "name": name, "has_secret": integration.has_secret})
    return integration


def update(db: Session, integration: Integration, *, name: str | None = None, config: dict | None = None,
           api_token: str | None = None) -> None:
    """Change what's given. A new API key makes the connection untested again."""
    changed = []
    if name is not None:
        integration.name = name
        changed.append("name")
    if config is not None:
        integration.config = config
        changed.append("config")
    if api_token is not None:
        integration.encrypted_secret = encrypt_secret(api_token)
        mark(integration, IntegrationStatus.PENDING)
        changed.append("api_token")
    if changed:
        audit.record(db, "integration.updated", "integration", integration.id, {"fields": changed})


def delete(db: Session, integration: Integration) -> None:
    audit.record(db, "integration.deleted", "integration", integration.id, {"provider": integration.provider})
    db.delete(integration)


def test_connection(db: Session, integration: Integration, make_client: ClientFactory) -> dict:
    """Check the stored API key against Flagsmith and record the outcome on the integration.
    A rejected key is a result (`ok: false`), not an error. Commits."""
    try:
        with flagsmith_session(db, integration, make_client) as client:
            orgs = client.list_organisations()
    except FlagsmithError as exc:
        return {"ok": False, "detail": str(exc), "organisations": []}
    mark(integration, IntegrationStatus.CONNECTED)
    audit.record(db, "integration.connected", "integration", integration.id, {})
    db.commit()
    return {"ok": True, "detail": "Connected", "organisations": [o.get("name", "") for o in orgs]}


def is_default(db: Session, integration: Integration) -> bool:
    default = default_flagsmith(db)
    return default is not None and default.id == integration.id


DETAIL_MAX = Integration.status_detail.type.length


def mark(integration: Integration, status: IntegrationStatus, detail: str | None = None) -> None:
    integration.status = status
    integration.status_detail = detail[:DETAIL_MAX] if detail else None


@contextmanager
def flagsmith_session(db: Session, integration: Integration, make_client: ClientFactory) -> Iterator[FlagsmithClient]:
    """A Flagsmith client for the integration. If Flagsmith fails, the integration is marked
    as failing (and audited) in its own commit before the error propagates."""
    try:
        with make_client(integration) as client:
            yield client
    except FlagsmithError as exc:
        db.rollback()
        integration = db.get(Integration, integration.id)
        mark(integration, IntegrationStatus.ERROR, str(exc))
        audit.record(db, "integration.error", "integration", integration.id, {"error": str(exc)[:DETAIL_MAX]})
        db.commit()
        raise
