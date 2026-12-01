from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import get_or_404
from app.models.integration import Integration
from app.schemas.integration import (
    ConnectionTestResult,
    FlagsmithEnvironment,
    FlagsmithProject,
    IntegrationCreate,
    IntegrationResponse,
    IntegrationUpdate,
    SyncResult,
)
from app.services import integrations
from app.services.flagsmith import ClientFactory, get_flagsmith_client_factory
from app.services.flagsmith_sync import sync_flagsmith

router = APIRouter(prefix="/integrations", tags=["Integrations"])


def _out(db: Session, integration: Integration) -> IntegrationResponse:
    return IntegrationResponse.model_validate(integration).model_copy(
        update={"is_default": integrations.is_default(db, integration)})


@router.get("", response_model=list[IntegrationResponse])
def list_integrations(db: Session = Depends(get_db)):
    return [_out(db, i) for i in db.scalars(select(Integration).order_by(Integration.created_at.desc())).all()]


@router.get("/{integration_id}", response_model=IntegrationResponse)
def get_integration(integration_id: str, db: Session = Depends(get_db)):
    return _out(db, get_or_404(db, Integration, integration_id, "Integration"))


@router.post("", response_model=IntegrationResponse, status_code=201)
def create_integration(payload: IntegrationCreate, db: Session = Depends(get_db)):
    integration = integrations.create(db, provider=payload.provider, name=payload.name,
                                      config=payload.config.model_dump(exclude_none=True), api_token=payload.api_token)
    db.commit()
    db.refresh(integration)
    return _out(db, integration)


@router.patch("/{integration_id}", response_model=IntegrationResponse)
def update_integration(integration_id: str, payload: IntegrationUpdate, db: Session = Depends(get_db)):
    integration = get_or_404(db, Integration, integration_id, "Integration")
    integrations.update(db, integration, name=payload.name, api_token=payload.api_token,
                        config=payload.config.model_dump(exclude_none=True) if payload.config is not None else None)
    db.commit()
    db.refresh(integration)
    return _out(db, integration)


@router.delete("/{integration_id}", status_code=204)
def delete_integration(integration_id: str, db: Session = Depends(get_db)):
    integrations.delete(db, get_or_404(db, Integration, integration_id, "Integration"))
    db.commit()


# --- Flagsmith ------------------------------------------------------------

@router.post("/{integration_id}/test", response_model=ConnectionTestResult)
def test_connection(integration_id: str, db: Session = Depends(get_db),
                    make_client: ClientFactory = Depends(get_flagsmith_client_factory)):
    """Check the stored API key against Flagsmith and update the integration status.
    A rejected key is a result (`ok: false`), not an error."""
    return integrations.test_connection(db, integrations.flagsmith(db, integration_id), make_client)


@router.get("/{integration_id}/flagsmith/projects", response_model=list[FlagsmithProject])
def flagsmith_projects(integration_id: str, db: Session = Depends(get_db),
                       make_client: ClientFactory = Depends(get_flagsmith_client_factory)):
    integration = integrations.flagsmith(db, integration_id)
    with integrations.flagsmith_session(db, integration, make_client) as client:
        return client.list_projects()


@router.get("/{integration_id}/flagsmith/projects/{project_id}/environments",
            response_model=list[FlagsmithEnvironment])
def flagsmith_environments(integration_id: str, project_id: int, db: Session = Depends(get_db),
                           make_client: ClientFactory = Depends(get_flagsmith_client_factory)):
    integration = integrations.flagsmith(db, integration_id)
    with integrations.flagsmith_session(db, integration, make_client) as client:
        return client.list_environments(project_id)


@router.post("/{integration_id}/sync", response_model=SyncResult)
def sync_integration(integration_id: str, db: Session = Depends(get_db),
                     make_client: ClientFactory = Depends(get_flagsmith_client_factory)):
    """Import/update flags from the configured Flagsmith project (and environment state)."""
    integration = integrations.flagsmith(db, integration_id)
    with integrations.flagsmith_session(db, integration, make_client) as client:
        stats = sync_flagsmith(db, integration, client)
    db.commit()
    return stats
