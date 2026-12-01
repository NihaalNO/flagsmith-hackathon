"""The tests' database (in-memory SQLite, never Supabase), the default workspace, and who is signed in."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.auth import get_current_user
from app.core.context import CurrentUser, current_actor
from app.main import app

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

WS_ID = "ws-acme"


def seed_workspace(ws_id=WS_ID, installation_id="42", login="acme", members=("user-1", "gh-user-1")):
    from app.models.workspace import Workspace, WorkspaceMember
    with TestingSession() as db:
        db.add(Workspace(id=ws_id, installation_id=installation_id, name=login, github_account_id="900",
                         github_account_login=login, github_account_type="Organization"))
        for uid in members:
            db.add(WorkspaceMember(workspace_id=ws_id, user_id=uid, role="member"))
        db.commit()


def sign_in_as(user_id: str, email: str | None = None, github_id: str | None = None,
               github_login: str | None = None) -> None:
    """Every request is now made by this user (as the real auth dependency would set it up)."""
    async def user():
        current_actor.set(email or user_id)
        return CurrentUser(id=user_id, email=email, role="authenticated", github_id=github_id, github_login=github_login)
    app.dependency_overrides[get_current_user] = user
