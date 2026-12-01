"""Lifecycle-engine integration: POST/GET /api/flags/{id}/analysis."""

from datetime import timedelta

import pytest

from app.core.config import settings
from app.models.flag import Flag
from app.services.engine import llm_provider
from tests.db import TestingSession
from tests.fakes import TS_FILES, FakeGitHub, add_repo, use_github


@pytest.fixture()
def setup(client):
    add_repo()
    fake = use_github(FakeGitHub(files=TS_FILES))
    flag = client.post("/api/flags", json={"name": "new_checkout", "environment": "Production", "enabled": True}).json()
    return client, fake, flag


def test_analysis_runs_engine_and_is_stored(setup):
    client, fake, flag = setup
    r = client.post(f"/api/flags/{flag['id']}/analysis", json={"use_llm": False})
    assert r.status_code == 201, r.text
    body = r.json()
    assert fake.tarballs == 1
    assert body["repositories"] == [{"full_name": "acme/web", "commit_sha": "abc123"}]
    # SDK-aware discovery: the comment mention is not a reference; the dynamic call is reported separately
    refs = body["result"]["analysis"]["references"]
    assert [(x["location"]["file_path"], x["location"]["line"]) for x in refs] == [("src/checkout.ts", 3)]
    assert body["confirmed_references"] == 1 and body["dynamic_references"] == 1
    branch = body["result"]["analysis"]["branches"][0]
    assert branch["kind"] == "if_else" and branch["determinable"] is True
    # A flag created just now is young: never recommended for cleanup
    assert body["stale_status"] == "not_stale"
    assert any(e["kind"] == "flag_age" for e in body["result"]["stale_finding"]["evidence"])
    assert body["result"]["lifecycle_evaluation"]["is_recommendation"] is True
    assert body["result"]["cleanup_plan"]["llm"]["status"] == "not_configured"
    assert body["result"]["patch"] is None
    assert body["created_by"] == "tester@example.com"

    latest = client.get(f"/api/flags/{flag['id']}/analysis").json()
    assert latest["id"] == body["id"] and latest["result"] == body["result"]
    history = client.get(f"/api/flags/{flag['id']}/analyses").json()
    assert [h["id"] for h in history] == [body["id"]]
    logs = client.get("/api/audit-logs?resource_type=flag").json()
    assert any(l["action"] == "flag.analyzed" for l in logs)


def test_analysis_never_changes_the_flag(setup):
    client, _, flag = setup
    client.post(f"/api/flags/{flag['id']}/analysis", json={"use_llm": False})
    after = client.get(f"/api/flags/{flag['id']}").json()
    assert after["lifecycle_status"] == flag["lifecycle_status"] == "created"
    assert after["enabled"] is True and after["updated_at"] == flag["updated_at"]


def test_non_production_environment_means_insufficient_evidence(client):
    add_repo()
    use_github(FakeGitHub(files=TS_FILES))
    flag = client.post("/api/flags", json={"name": "new_checkout", "environment": "Development", "enabled": True}).json()
    with TestingSession() as db:  # make it old enough that age doesn't decide
        f = db.get(Flag, flag["id"])
        f.created_at = f.created_at - timedelta(days=400)
        db.commit()
    body = client.post(f"/api/flags/{flag['id']}/analysis", json={"use_llm": False}).json()
    assert body["stale_status"] == "insufficient_evidence"
    missing = {m["kind"] for m in body["result"]["stale_finding"]["missing_evidence"]}
    assert "production_state" in missing


def test_history_keeps_every_run(setup):
    client, _, flag = setup
    ids = [client.post(f"/api/flags/{flag['id']}/analysis", json={"use_llm": False}).json()["id"] for _ in range(2)]
    history = [h["id"] for h in client.get(f"/api/flags/{flag['id']}/analyses").json()]
    assert sorted(history) == sorted(ids)


def test_not_analyzed_yet_and_unknown_flag(client):
    flag = client.post("/api/flags", json={"name": "x"}).json()
    r = client.get(f"/api/flags/{flag['id']}/analysis")   # never analyzed: a normal state, not an error
    assert r.status_code == 200 and r.json() is None
    assert client.post("/api/flags/nope/analysis", json={}).status_code == 404


def test_needs_a_connected_repository(client):
    flag = client.post("/api/flags", json={"name": "x"}).json()
    r = client.post(f"/api/flags/{flag['id']}/analysis", json={})
    assert r.status_code == 400 and "GitHub" in r.json()["detail"]


def test_github_failure_is_502(client):
    add_repo()
    use_github(FakeGitHub(fail=True))
    flag = client.post("/api/flags", json={"name": "x"}).json()
    assert client.post(f"/api/flags/{flag['id']}/analysis", json={}).status_code == 502


def test_other_workspaces_analyses_are_invisible(setup):
    client, _, _ = setup
    from app.models.flag_analysis import FlagAnalysis
    from app.models.workspace import Workspace
    with TestingSession() as db:
        db.add(Workspace(id="ws-other", installation_id="99", name="other", github_account_id="901",
                         github_account_login="other", github_account_type="Organization"))
        db.add(Flag(id="flag-other", workspace_id="ws-other", name="secret_flag"))
        db.add(FlagAnalysis(id="an-other", workspace_id="ws-other", flag_id="flag-other", engine_version="0",
                            stale_status="not_stale", stale_confidence=0.5, cleanup_direction="undetermined",
                            suggested_state="created", recommended_action="no_action", llm_status="not_configured",
                            result={}))
        db.commit()
    assert client.get("/api/flags/flag-other/analysis").status_code == 404
    assert client.get("/api/flags/flag-other/analyses").status_code == 404
    assert client.post("/api/flags/flag-other/analysis", json={}).status_code == 404


def test_llm_provider_comes_from_settings(setup, monkeypatch):
    """FLAGPILOT_LLM_PROVIDER in .env reaches the planner (pydantic-settings, not os.environ)."""
    client, _, flag = setup
    monkeypatch.setattr(settings, "flagpilot_llm_provider", "mock")
    body = client.post(f"/api/flags/{flag['id']}/analysis", json={}).json()
    assert body["llm_status"] == "used" and body["result"]["cleanup_plan"]["llm"]["provider"] == "mock"
    off = client.post(f"/api/flags/{flag['id']}/analysis", json={"use_llm": False}).json()
    assert off["llm_status"] == "not_configured"


def _llm_settings(monkeypatch, **values):
    base = {"flagpilot_llm_provider": "", "flagpilot_llm_model": "", "flagpilot_llm_base_url": "",
            "flagpilot_llm_api_key": "", "flagpilot_llm_json_mode": "auto", "groq_api_key": ""}
    for k, v in {**base, **values}.items():
        monkeypatch.setattr(settings, k, v)


def test_openai_compatible_provider_from_settings(monkeypatch):
    """FLAGPILOT_LLM_BASE_URL / _MODEL / _API_KEY configure the OpenAI-compatible provider."""
    _llm_settings(monkeypatch, flagpilot_llm_provider="openai-compatible", flagpilot_llm_model="gpt-test",
                  flagpilot_llm_base_url="http://127.0.0.1:9999/v1", flagpilot_llm_api_key="sk-test")
    p = llm_provider()
    assert (p.name, p.model, p.endpoint) == ("openai-compatible", "gpt-test", "http://127.0.0.1:9999/v1/chat/completions")
    assert p.api_key == "sk-test"


def test_groq_provider_from_settings(monkeypatch):
    """FLAGPILOT_LLM_PROVIDER=groq uses GROQ_API_KEY and Groq's defaults; FLAGPILOT_LLM_API_KEY wins."""
    _llm_settings(monkeypatch, flagpilot_llm_provider="groq", groq_api_key="gsk_test")
    p = llm_provider()
    assert (p.name, p.model, p.endpoint) == ("groq", "openai/gpt-oss-120b", "https://api.groq.com/openai/v1/chat/completions")
    assert p.api_key == "gsk_test"
    _llm_settings(monkeypatch, flagpilot_llm_provider="groq", groq_api_key="gsk_test", flagpilot_llm_api_key="gsk_other")
    assert llm_provider().api_key == "gsk_other"


def test_groq_without_a_key_is_a_clear_503(setup, monkeypatch):
    client, _, flag = setup
    _llm_settings(monkeypatch, flagpilot_llm_provider="groq")
    r = client.post(f"/api/flags/{flag['id']}/analysis", json={})
    assert r.status_code == 503 and "GROQ_API_KEY" in r.json()["detail"]


@pytest.mark.parametrize("overrides,needle", [
    ({"flagpilot_llm_base_url": ""}, "base URL"),
    ({"flagpilot_llm_model": ""}, "model name"),
    ({"flagpilot_llm_provider": "gpt-5000"}, "unknown LLM provider"),
])
def test_misconfigured_llm_provider_is_a_clear_503(setup, monkeypatch, overrides, needle):
    client, _, flag = setup
    values = {"flagpilot_llm_provider": "openai-compatible", "flagpilot_llm_model": "m",
              "flagpilot_llm_base_url": "http://localhost:11434/v1", **overrides}
    for k, v in values.items():
        monkeypatch.setattr(settings, k, v)
    r = client.post(f"/api/flags/{flag['id']}/analysis", json={})
    assert r.status_code == 503 and "LLM provider misconfigured" in r.json()["detail"] and needle in r.json()["detail"]
    # deterministic analysis still works when the LLM is not requested
    assert client.post(f"/api/flags/{flag['id']}/analysis", json={"use_llm": False}).status_code == 201


def test_one_unreadable_repository_does_not_fail_the_analysis(setup):
    """A repo GitHub can't serve (empty, deleted, access removed) is skipped with a note."""
    client, _, flag = setup
    add_repo("acme/empty")
    r = client.post(f"/api/flags/{flag['id']}/analysis", json={"use_llm": False})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["repositories"] == [{"full_name": "acme/web", "commit_sha": "abc123"}]
    notes = body["result"]["data_notes"]
    assert any(n.startswith("repository skipped") and "acme/empty" in n for n in notes)
    assert any("no repository is linked" in n for n in notes)   # fallback to every connected repo is explained
    assert body["confirmed_references"] == 1


def test_analysis_fails_only_when_no_repository_can_be_read(client):
    add_repo("acme/empty")
    use_github(FakeGitHub())
    flag = client.post("/api/flags", json={"name": "x"}).json()
    r = client.post(f"/api/flags/{flag['id']}/analysis", json={})
    assert r.status_code == 502
    assert "could not read any repository" in r.json()["detail"] and "acme/empty (main)" in r.json()["detail"]
