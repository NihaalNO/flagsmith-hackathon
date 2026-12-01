from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from lifecycle_engine.agents.llm import MockLLMProvider
from lifecycle_engine.api.router import add_error_handlers, create_router
from lifecycle_engine.api.errors import to_error
from lifecycle_engine.api.service import EngineService, EngineSettings
from lifecycle_engine.schemas.common import ErrorResponse
from lifecycle_engine.schemas.stale import StaleStatus

from tests.builders import NOW, sample_configs
from tests.conftest import CHECKOUT, PRICING, SAMPLES

REPOS = [CHECKOUT.model_dump(), PRICING.model_dump()]


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    svc = EngineService(EngineSettings(allowed_roots=[SAMPLES]), llm=MockLLMProvider())
    app.include_router(create_router(svc), prefix="/api/v1/engine")
    add_error_handlers(app)
    return TestClient(app)


def cfg(name):
    return sample_configs()[name].model_dump(mode="json")


def test_discover(client):
    r = client.post("/api/v1/engine/discover", json={"repositories": REPOS})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["dynamic"] == 2 and body["repositories"] == ["acme/checkout-web", "acme/pricing-service"]


def test_analyze_and_evaluate(client):
    r = client.post("/api/v1/engine/flags/analyze", json={"repositories": REPOS, "flag_name": "new_checkout", "configuration": cfg("new_checkout")})
    assert r.status_code == 200 and r.json()["feature_scope"] == "full_feature_candidate"
    r = client.post("/api/v1/engine/lifecycle/evaluate", json={"repositories": REPOS, "flag_name": "dark_mode",
                                                              "configuration": cfg("dark_mode"), "as_of": NOW.isoformat()})
    assert r.status_code == 200 and r.json()["suggested_state"] == "rolling_out" and r.json()["is_recommendation"] is True


def test_stale_detect_sorted(client):
    r = client.post("/api/v1/engine/stale/detect", json={
        "repositories": REPOS, "configurations": list(map(cfg, sample_configs())), "as_of": NOW.isoformat()})
    assert r.status_code == 200
    body = r.json()
    assert body["counts"]["not_stale"] >= 3
    assert all(f["requires_human_decision"] for f in body["findings"])
    # most advanced status first, then the most confident, then by name
    keys = [(-list(StaleStatus).index(StaleStatus(f["status"])), -f["confidence"], f["flag_name"]) for f in body["findings"]]
    assert keys == sorted(keys) and len({f["status"] for f in body["findings"]}) > 1


def test_cleanup_plan_and_patch(client):
    r = client.post("/api/v1/engine/cleanup/plan", json={"repositories": REPOS, "flag_name": "legacy_search",
                                                        "configuration": cfg("legacy_search"), "as_of": NOW.isoformat()})
    assert r.status_code == 200
    assert r.json()["plan"]["recommended_action"] == "request_owner_review" and r.json()["patch"] is None
    r = client.post("/api/v1/engine/cleanup/patch", json={"repositories": REPOS, "flag_name": "legacy_search",
                                                         "configuration": cfg("legacy_search")})
    assert r.status_code == 200 and r.json()["direction"] == "keep_disabled_path" and r.json()["files"]


def test_transition_errors_use_shared_format(client):
    lc = {"flag_id": "acme-web:new_checkout", "flag_name": "new_checkout", "state": "created"}
    r = client.post("/api/v1/engine/lifecycle/transition", json={"lifecycle": lc, "to_state": "retired", "actor": "a", "reason": "r"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"
    lc["state"] = "cleanup_in_progress"
    r = client.post("/api/v1/engine/lifecycle/transition", json={"lifecycle": lc, "to_state": "retired", "actor": "a", "reason": "r"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "transition_requirements_not_met"
    assert "cleanup_verified" in r.json()["error"]["details"]["missing_evidence"]


def test_path_outside_allowed_roots_rejected(client, tmp_path):
    r = client.post("/api/v1/engine/discover", json={"repositories": [{"repository": "x", "root_path": str(tmp_path)}]})
    assert r.status_code == 403 and r.json()["error"]["code"] == "path_not_allowed"
    r = client.post("/api/v1/engine/discover", json={"repositories": [{"repository": "x", "root_path": str(SAMPLES / "nope")}]})
    assert r.status_code == 404


def test_request_commands_rejected_by_default(client):
    patch = client.post("/api/v1/engine/cleanup/patch", json={"repositories": REPOS, "flag_name": "legacy_search",
                                                             "direction": "keep_disabled_path"}).json()
    r = client.post("/api/v1/engine/cleanup/verify", json={
        "repositories": REPOS, "patch": patch,
        "commands": [{"name": "x", "kind": "tests", "repository": "acme/checkout-web", "argv": ["rm", "-rf", "/"]}]})
    assert r.status_code == 403 and r.json()["error"]["code"] == "commands_not_allowed"


def test_validation_errors_are_structured(client):
    r = client.post("/api/v1/engine/discover", json={"repositories": []})
    assert r.status_code == 422
    error = ErrorResponse.model_validate(r.json()).error
    assert error.code == "validation_error" and error.details["errors"][0]["loc"][-1] == "repositories"


def test_misspelt_policy_weight_is_rejected(client):
    r = client.post("/api/v1/engine/stale/detect", json={"repositories": REPOS, "configurations": [],
                                                        "policy": {"weights": {"agee": 0.1}}})
    assert r.status_code == 422 and ErrorResponse.model_validate(r.json()).error.code == "validation_error"


def test_validation_error_raised_inside_the_engine_maps_to_422():
    with pytest.raises(ValidationError) as exc:
        ErrorResponse.model_validate({"error": {}})
    status, body = to_error(exc.value)
    assert status == 422 and body.error.code == "validation_error" and body.error.details["errors"]


def test_unexpected_errors_are_logged_and_answered_in_shared_format(caplog):
    class Broken(EngineService):
        def discover(self, req):
            raise RuntimeError("bug")

    app = FastAPI()
    app.include_router(create_router(Broken(EngineSettings(allowed_roots=[SAMPLES]))))
    r = TestClient(app).post("/discover", json={"repositories": REPOS})
    assert r.status_code == 500 and ErrorResponse.model_validate(r.json()).error.code == "internal_error"
    assert any(rec.exc_info and "bug" in str(rec.exc_info[1]) for rec in caplog.records)
