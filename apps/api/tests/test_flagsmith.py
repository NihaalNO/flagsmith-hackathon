import json

from app.models.integration import Integration
from tests.db import TestingSession
from tests.fakes import GOOD_KEY, add_flagsmith


def make_integration(client, token=GOOD_KEY, **config):
    """A connection configured for project 5, mirroring its Production environment."""
    return add_flagsmith(client, token, project_id=5, environment_key="env-prod", **config)


def test_token_is_write_only_and_encrypted(client, fake):
    integ = make_integration(client)
    assert integ["has_secret"] is True
    assert GOOD_KEY not in json.dumps(integ)
    with TestingSession() as db:
        stored = db.get(Integration, integ["id"]).encrypted_secret
    assert stored and GOOD_KEY not in stored


def test_connection_ok_and_bad_key(client, fake):
    integ = make_integration(client)
    r = client.post(f"/api/integrations/{integ['id']}/test").json()
    assert r == {"ok": True, "detail": "Connected", "organisations": ["Acme"]}
    assert client.get(f"/api/integrations/{integ['id']}").json()["status"] == "connected"

    bad = make_integration(client, token="wrong")
    r = client.post(f"/api/integrations/{bad['id']}/test").json()
    assert r["ok"] is False and "rejected" in r["detail"]
    assert client.get(f"/api/integrations/{bad['id']}").json()["status"] == "error"


def test_browse_projects_and_environments(client, fake):
    integ = make_integration(client)
    assert client.get(f"/api/integrations/{integ['id']}/flagsmith/projects").json()[0]["name"] == "web-app"
    envs = client.get(f"/api/integrations/{integ['id']}/flagsmith/projects/5/environments").json()
    assert envs == [{"id": 7, "name": "Production", "api_key": "env-prod"}]


def test_sync_imports_links_updates(client, fake):
    # Pre-existing FlagPilot-only flag with a matching name gets adopted, keeping lifecycle.
    local = client.post("/api/flags", json={"name": "dark_mode"}).json()
    client.post(f"/api/flags/{local['id']}/lifecycle", json={"status": "in_development"})

    integ = make_integration(client)
    r = client.post(f"/api/integrations/{integ['id']}/sync")
    assert r.status_code == 200, r.text
    result = r.json()
    # This fake serves neither tags nor per-environment state (see test_flagsmith_environments.py).
    warnings = result.pop("warnings")
    assert result.pop("environment_states") == 0
    assert any("tags not read" in w for w in warnings) and any("no per-environment state" in w for w in warnings)
    assert result == {"projects": ["web-app"], "created": 1, "linked": 1, "updated": 1,
                      "unchanged": 0, "conflicts": [], "missing_in_flagsmith": []}

    flags = {f["name"]: f for f in client.get("/api/flags").json()}
    assert flags["new_checkout"]["flagsmith_id"] == "11"
    assert flags["new_checkout"]["enabled"] is True          # environment state, not default
    assert flags["new_checkout"]["project_name"] == "web-app"
    assert flags["new_checkout"]["environment"] == "Production"
    assert flags["dark_mode"]["enabled"] is False            # identity override ignored
    assert flags["dark_mode"]["lifecycle_status"] == "in_development"  # sync never touches lifecycle

    # Second sync: nothing changes. Then remove a feature upstream.
    assert client.post(f"/api/integrations/{integ['id']}/sync").json()["unchanged"] == 2
    fake.features = fake.features[:1]
    assert client.post(f"/api/integrations/{integ['id']}/sync").json()["missing_in_flagsmith"] == ["dark_mode"]


def test_sync_without_linked_projects_syncs_visible_ones(client, fake):
    # Used to fail with "Nothing to sync"; now it imports from the projects the key can see.
    r = client.post(f"/api/integrations/{add_flagsmith(client)['id']}/sync")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["projects"] == ["web-app"] and body["created"] == 2
    assert any("No repository is linked" in w for w in body["warnings"])


def test_create_flag_in_flagsmith(client, fake):
    integ = make_integration(client)
    r = client.post("/api/flags", json={"name": "beta_search", "integration_id": integ["id"], "enabled": True})
    assert r.status_code == 201, r.text
    assert r.json()["flagsmith_id"] == "102"
    post = [q for q in fake.requests if q.method == "POST"][0]
    assert json.loads(post.content) == {"name": "beta_search", "default_enabled": True}


def test_create_flag_flagsmith_failure_stores_nothing(client, fake):
    integ = make_integration(client, token="wrong")
    r = client.post("/api/flags", json={"name": "beta_search", "integration_id": integ["id"]})
    assert r.status_code == 502
    assert client.get("/api/flags").json() == []


def test_the_oldest_connection_with_a_key_is_the_default(client, fake):
    first = make_integration(client)
    second = make_integration(client)
    listed = {i["id"]: i["is_default"] for i in client.get("/api/integrations").json()}
    assert listed == {first["id"]: True, second["id"]: False}
