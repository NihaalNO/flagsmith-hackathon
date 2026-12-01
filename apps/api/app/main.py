import json
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from lifecycle_engine import ENGINE_VERSION
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_workspace
from app.api.routes import analysis, audit_logs, experiments, flags, github, integrations, repositories, workspaces
from app.core.auth import get_current_user
from app.core.context import CurrentUser
from app.core.config import settings
from app.core.database import get_db
from app.core.errors import Unavailable, install_error_handlers
from app.services.engine import llm_label, llm_provider

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Feature flag lifecycle management platform",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
install_error_handlers(app)

# Tables are managed by Alembic migrations (`alembic upgrade head`), not create_all().
# Every /api route except /api/health requires a valid Supabase Auth token, and all
# data routes run inside one workspace (isolation enforced in core/tenancy.py).
app.include_router(workspaces.router, prefix="/api", dependencies=[Depends(get_current_user)])
for module in (flags, analysis, repositories, integrations, github, audit_logs, experiments):
    app.include_router(module.router, prefix="/api",
                       dependencies=[Depends(get_current_user), Depends(get_workspace)])
# Event ingestion is called by the customer's application with the experiment's own key,
# not a user token; it resolves the experiment (and its workspace) from that key.
app.include_router(experiments.events_router, prefix="/api")


@app.get("/api/health", tags=["Health"])
def health(session: Session = Depends(get_db)):
    """Public liveness check, including database reachability."""
    try:
        session.execute(text("select 1"))
        db = "ok"
    except SQLAlchemyError:
        db = "unreachable"
    # LLM: the provider name only, never keys. Not part of the status: without an LLM the
    # analysis still runs (plain summaries instead of written explanations).
    try:
        provider = llm_provider()
        llm = llm_label(provider) if provider else "none"
    except Unavailable:
        llm = "misconfigured"
    return JSONResponse(
        {"status": "ok" if db == "ok" else "degraded", "service": settings.app_name, "database": db,
         "engine": ENGINE_VERSION, "llm": llm},
        status_code=200 if db == "ok" else 503,
    )


@app.get("/api/me", tags=["Auth"])
def me(user: CurrentUser = Depends(get_current_user)):
    """The signed-in user, as seen by the API."""
    return {"id": user.id, "email": user.email, "role": user.role,
            "github_login": user.github_login, "github_id": user.github_id}


_DEV_LOGIN = (Path(__file__).parent / "static" / "dev_login.html").read_text()


@app.get("/dev/login", include_in_schema=False, response_class=HTMLResponse)
def dev_login():
    """Test page: sign in with GitHub via Supabase and copy an access token for /docs."""
    return (_DEV_LOGIN
            .replace('"__SUPABASE_URL__"', json.dumps(settings.supabase_url))
            .replace('"__SUPABASE_KEY__"', json.dumps(settings.supabase_publishable_key)))
