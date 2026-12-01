"""Fake GitHub and Flagsmith APIs for the tests, and helpers that plug them into the app.

The fakes stand in at the HTTP layer (httpx.MockTransport), so the real clients run."""

import io
import json
import tarfile

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.security import decrypt_secret
from app.main import app
from app.models.integration import Integration
from app.models.repository import Repository
from app.services.flagsmith import FlagsmithClient, get_flagsmith_client_factory
from app.services.github import GitHubAppClient, get_github_client_factory
from tests.db import WS_ID, TestingSession

PEM = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()).decode()


def make_tarball(files: dict[str, str]) -> bytes:
    """A GitHub-style tarball: every path under one `<owner>-<repo>-<sha>/` folder."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path, content in files.items():
            data = content.encode()
            info = tarfile.TarInfo(f"acme-web-abc123/{path}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


# Plain-text flag mentions in several languages, plus files the scan must skip.
REPO_FILES = {
    "src/checkout.ts": "if (flags.isEnabled('new_checkout')) {\n  render();\n}\nconst x = new_checkout_v2;\n",
    "src/banner.py": "show = client.is_enabled(\"promo_banner\")\n# promo_banner is old\n",
    "node_modules/lib/index.js": "new_checkout\n",          # skipped dir
    "assets/logo.png": "new_checkout",                       # skipped suffix
    "README.md": "Nothing here",
}

# A small TypeScript repo using the Flagsmith JS SDK (what the lifecycle engine parses).
TS_FILES = {
    "package.json": '{"name": "web", "scripts": {}}',
    "src/checkout.ts": (
        'import flagsmith from "flagsmith";\n'
        "export function total(items: number[]) {\n"
        '  if (flagsmith.hasFeature("new_checkout")) {\n'
        "    return items.reduce((a, b) => a + b, 0);\n"
        "  } else {\n"
        "    return Math.round(items.reduce((a, b) => a + b, 0));\n"
        "  }\n"
        "}\n"
    ),
    "src/experiments.ts": 'import flagsmith from "flagsmith";\nexport const on = (n: string) => flagsmith.hasFeature(n);\n',
    "src/comment.ts": "// new_checkout is mentioned here but never evaluated\n",
}


class FakeGitHub:
    """GitHub App with installation 42 (account "acme") that can see the repo acme/web."""

    def __init__(self, files: dict[str, str] = REPO_FILES, fail: bool = False):
        self.files, self.fail = files, fail
        self.requests: list[httpx.Request] = []
        self.tarballs = 0

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if self.fail:
            return httpx.Response(500, json={"message": "boom"})
        auth, p = req.headers.get("Authorization", ""), req.url.path
        if p == "/app/installations":
            assert auth.startswith("Bearer ")
            return httpx.Response(200, json=[{"id": 42, "account": {"login": "acme"}}])
        if p == "/app/installations/42/access_tokens":
            assert auth.startswith("Bearer ")
            return httpx.Response(201, json={"token": "ghs_inst"})
        assert auth == "token ghs_inst", f"{p} used {auth}"
        if p == "/installation/repositories":
            return httpx.Response(200, json={"total_count": 1, "repositories": [
                {"id": 7, "name": "web", "full_name": "acme/web", "default_branch": "main"}]})
        if p == "/repos/acme/web/commits/main":
            return httpx.Response(200, json={"sha": "abc123"})
        if p == "/repos/acme/web/tarball/abc123":
            self.tarballs += 1
            return httpx.Response(200, content=make_tarball(self.files), headers={"content-type": "application/x-gzip"})
        return httpx.Response(404, json={"message": "Not Found"})


GOOD_KEY = "org-key-123"


class FakeFlagsmith:
    """Flagsmith Management API: organisation 1 "Acme", project 5 "web-app" (features
    new_checkout and dark_mode, environment Production), and project 6 once created."""

    def __init__(self):
        self.features = [
            {"id": 11, "name": "new_checkout", "description": "New checkout", "default_enabled": False},
            {"id": 12, "name": "dark_mode", "description": None, "default_enabled": True},
        ]
        self.states = [
            {"id": 1, "feature": 11, "enabled": True, "identity": None, "feature_segment": None},
            {"id": 2, "feature": 12, "enabled": False, "identity": None, "feature_segment": None},
            # identity override must be ignored
            {"id": 3, "feature": 12, "enabled": True, "identity": 99, "feature_segment": None},
        ]
        self.requests: list[httpx.Request] = []
        self.projects = [{"id": 5, "name": "web-app", "organisation": 1}]
        self.repo_features: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("Authorization") != f"Api-Key {GOOD_KEY}":
            return httpx.Response(401, json={"detail": "Invalid key"})
        path, q = request.url.path, request.url.params
        if path == "/api/v1/organisations/":
            return httpx.Response(200, json={"count": 1, "next": None, "results": [{"id": 1, "name": "Acme"}]})
        if path == "/api/v1/projects/" and request.method == "POST":
            body = json.loads(request.content)
            project = {"id": 5 + len(self.projects), "name": body["name"], "organisation": body["organisation"]}
            self.projects.append(project)
            return httpx.Response(201, json=project)
        if path == "/api/v1/projects/":
            return httpx.Response(200, json=self.projects)
        if path == "/api/v1/environments/" and q.get("project") == "6":
            return httpx.Response(200, json={"count": 2, "next": None, "results": [
                {"id": 8, "name": "Development", "api_key": "env-dev6"},
                {"id": 9, "name": "Production", "api_key": "env-prod6"}]})
        if path == "/api/v1/projects/6/features/" and request.method == "GET":
            return httpx.Response(200, json={"count": len(self.repo_features), "next": None,
                                             "results": self.repo_features})
        if path == "/api/v1/projects/6/features/" and request.method == "POST":
            body = json.loads(request.content)
            feature = {"id": 600 + len(self.repo_features), "description": None, "default_enabled": False, **body}
            self.repo_features.append(feature)
            return httpx.Response(201, json=feature)
        if path == "/api/v1/environments/env-dev6/featurestates/":
            return httpx.Response(200, json={"count": 1, "next": None, "results": [
                {"id": 60, "feature": f["id"], "enabled": True, "identity": None, "feature_segment": None}
                for f in self.repo_features]})
        if path == "/api/v1/environments/" and q.get("project") == "5":
            return httpx.Response(200, json={"count": 1, "next": None,
                                             "results": [{"id": 7, "name": "Production", "api_key": "env-prod"}]})
        if path == "/api/v1/projects/5/features/" and request.method == "GET":
            # two pages to exercise pagination
            if q.get("page") == "2":
                return httpx.Response(200, json={"count": 2, "next": None, "results": self.features[1:]})
            return httpx.Response(200, json={"count": 2, "results": self.features[:1],
                                             "next": "https://api.flagsmith.com/api/v1/projects/5/features/?page=2"})
        if path == "/api/v1/projects/5/features/" and request.method == "POST":
            body = json.loads(request.content)
            feature = {"id": 100 + len(self.features), "description": None, "default_enabled": False, **body}
            self.features.append(feature)
            return httpx.Response(201, json=feature)
        if path == "/api/v1/environments/env-prod/featurestates/":
            return httpx.Response(200, json={"count": 3, "next": None, "results": self.states})
        return httpx.Response(404, json={"detail": "not found"})


def use_github(fake):
    """Serve the app's GitHub calls from `fake` (anything with a `handler(request)`)."""
    app.dependency_overrides[get_github_client_factory] = lambda: (
        lambda: GitHubAppClient(1, PEM, transport=httpx.MockTransport(fake.handler)))
    return fake


def use_flagsmith(fake):
    """Serve the app's Flagsmith calls from `fake`, with each integration's real stored key."""
    def factory(integration: Integration) -> FlagsmithClient:
        return FlagsmithClient(decrypt_secret(integration.encrypted_secret), transport=httpx.MockTransport(fake.handler))

    app.dependency_overrides[get_flagsmith_client_factory] = lambda: factory
    return fake


def add_flagsmith(client, token: str = GOOD_KEY, name: str = "Flagsmith", **config) -> dict:
    """Create a Flagsmith integration through the API."""
    r = client.post("/api/integrations", json={"provider": "flagsmith", "name": name, "api_token": token,
                                               **({"config": config} if config else {})})
    assert r.status_code == 201, r.text
    return r.json()


def add_repo(full_name: str = "acme/web", ws: str = WS_ID, installation_id: str | None = "42", **fields) -> None:
    with TestingSession() as db:
        db.add(Repository(workspace_id=ws, full_name=full_name, name=full_name.split("/")[1], default_branch="main",
                          installation_id=installation_id, **fields))
        db.commit()
