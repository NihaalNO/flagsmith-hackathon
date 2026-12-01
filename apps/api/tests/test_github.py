import httpx
import jwt
from cryptography.hazmat.primitives import serialization

from app.services.code_scan import scan_tarball
from app.services.github import GitHubAppClient
from tests.fakes import PEM, REPO_FILES, FakeFlagsmith, FakeGitHub, add_flagsmith, make_tarball, use_flagsmith


def test_scanner_matches_whole_identifiers_and_skips_noise():
    res = scan_tarball(make_tarball(REPO_FILES), ["new_checkout", "promo_banner", "unused"])
    found = sorted((r.flag_name, r.path, r.line) for r in res.references)
    assert found == [("new_checkout", "src/checkout.ts", 1),
                     ("promo_banner", "src/banner.py", 1), ("promo_banner", "src/banner.py", 2)]
    assert res.files_scanned == 3


def test_app_jwt_is_valid_rs256():
    tok = GitHubAppClient(123, PEM).app_jwt()
    public = serialization.load_pem_private_key(PEM.encode(), None).public_key()
    claims = jwt.decode(tok, public, algorithms=["RS256"])
    assert claims["iss"] == "123" and claims["exp"] - claims["iat"] <= 600


def test_installation_token_is_reused_within_a_client():
    fake = FakeGitHub()
    with GitHubAppClient(1, PEM, transport=httpx.MockTransport(fake.handler)) as gh:
        gh.list_installation_repos("42")
        gh.branch_head_sha("42", "acme/web", "main")
    assert sum(q.url.path.endswith("/access_tokens") for q in fake.requests) == 1


def test_sync_scan_and_references(client, gh):
    client.post("/api/flags", json={"name": "new_checkout"})
    promo = client.post("/api/flags", json={"name": "promo_banner"}).json()

    r = client.post("/api/github/sync")
    assert r.status_code == 200, r.text
    assert r.json() == {"repositories_added": 1, "repositories_updated": 0,
                        "repositories": ["acme/web"], "projects_created": [], "projects_linked": [],
                        "project_errors": ["No Flagsmith integration with an API key; projects not created"]}
    repo = client.get("/api/repositories").json()[0]
    assert repo["installation_id"] == "42"
    assert any(i["provider"] == "github" for i in client.get("/api/integrations").json())

    r = client.post(f"/api/repositories/{repo['id']}/scan")
    assert r.status_code == 200, r.text
    assert r.json()["references"] == 3 and r.json()["commit_sha"] == "abc123"
    assert r.json()["flags"] == [{"flag": "new_checkout", "references": 1},
                                 {"flag": "promo_banner", "references": 2}]

    refs = client.get(f"/api/flags/{promo['id']}/references").json()
    assert [x["line"] for x in refs] == [1, 2]
    assert refs[0]["url"] == "https://github.com/acme/web/blob/abc123/src/banner.py#L1"

    # Re-scan replaces old references instead of duplicating them; second sync updates.
    client.post(f"/api/repositories/{repo['id']}/scan")
    assert len(client.get(f"/api/flags/{promo['id']}/references").json()) == 2
    assert client.post("/api/github/sync").json()["repositories_updated"] == 1


def test_scan_requires_app_connected_repo(client, gh):
    repo = client.post("/api/repositories", json={"full_name": "acme/manual"}).json()
    assert client.post(f"/api/repositories/{repo['id']}/scan").status_code == 400


def test_install_url(client, monkeypatch):
    from app.core import config
    monkeypatch.setattr(config.settings, "github_app_slug", "flagpilot-hackathon")
    assert client.get("/api/github/install-url").json() == {
        "url": "https://github.com/apps/flagpilot-hackathon/installations/new"}


def test_each_repo_gets_its_own_flagsmith_project(client, gh):
    fs = use_flagsmith(FakeFlagsmith())
    integ = add_flagsmith(client)

    # 1. GitHub sync creates a Flagsmith project named after the repo.
    r = client.post("/api/github/sync").json()
    assert r["projects_created"] == ["acme/web"] and r["project_errors"] == []
    assert {"id": 6, "name": "acme/web", "organisation": 1} in fs.projects
    repo = client.get("/api/repositories").json()[0]
    assert repo["flagsmith_project_id"] == 6
    # Re-sync doesn't create it again.
    assert client.post("/api/github/sync").json()["projects_created"] == []
    assert len(fs.projects) == 2

    # 2. Creating a flag for the repo creates it in the repo's project.
    f = client.post("/api/flags", json={"name": "new_checkout", "repository_id": repo["id"]})
    assert f.status_code == 201, f.text
    assert f.json()["flagsmith_project_id"] == 6 and f.json()["project_name"] == "acme/web"
    assert fs.repo_features[0]["name"] == "new_checkout"
    # Same name in the same project -> 409; a local-only flag elsewhere is fine.
    assert client.post("/api/flags", json={"name": "new_checkout", "repository_id": repo["id"]}).status_code == 409
    assert client.post("/api/flags", json={"name": "promo_banner"}).status_code == 201

    # 3. Flagsmith sync covers the repo's project and mirrors its Development env.
    s = client.post(f"/api/integrations/{integ['id']}/sync").json()
    assert s["projects"] == ["acme/web"]
    flag = next(x for x in client.get("/api/flags").json() if x["name"] == "new_checkout")
    assert flag["environment"] == "Development" and flag["enabled"] is True

    # 4. Scan only looks for this project's flags (promo_banner is local-only -> ignored).
    scan = client.post(f"/api/repositories/{repo['id']}/scan").json()
    assert scan["flags"] == [{"flag": "new_checkout", "references": 1}]


def test_repository_names_are_unique_per_workspace_only(client, gh):
    """Another workspace may register a repository this one has; it neither fails nor learns it exists."""
    from tests.db import seed_workspace

    assert client.post("/api/github/sync").status_code == 200
    seed_workspace("ws-two", installation_id="88", login="two", members=("user-1",))
    r = client.post("/api/repositories", json={"full_name": "acme/web"}, headers={"X-Workspace-Id": "ws-two"})
    assert r.status_code == 201, r.text
