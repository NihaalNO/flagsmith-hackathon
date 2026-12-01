import os

from cryptography.fernet import Fernet

# Make tests self-contained (CI has no .env). Real env/.env values take precedence.
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())
os.environ.setdefault("SUPABASE_URL", "https://test-project.supabase.co")

import pytest  # noqa: E402
from fastapi.testclient import TestClient

from app import models  # noqa: F401
from app.core.auth import get_current_user
from app.core.database import Base, get_db
from app.main import app
from tests.db import TestingSession, engine, seed_workspace, sign_in_as

@pytest.fixture()
def client():
    Base.metadata.create_all(engine)
    seed_workspace()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    sign_in_as("user-1", "tester@example.com", github_id="1001", github_login="tester")
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)


@pytest.fixture()
def anon_client(client):
    """Same app, but with real token checking (no auth override)."""
    app.dependency_overrides.pop(get_current_user, None)
    return client


@pytest.fixture()
def gh(client):
    """Fake GitHub App (installation 42, repo acme/web with plain-text flag mentions)."""
    from tests.fakes import FakeGitHub, use_github
    return use_github(FakeGitHub())


@pytest.fixture()
def fake(client):
    """Fake Flagsmith (project 5 "web-app" with new_checkout and dark_mode)."""
    from tests.fakes import FakeFlagsmith, use_flagsmith
    return use_flagsmith(FakeFlagsmith())
