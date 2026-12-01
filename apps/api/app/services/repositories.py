"""Repositories of the current workspace: importing them from the GitHub App and scanning
their code for flag names."""

from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.models.base import utc_now
from app.models.flag import Flag
from app.models.flag_reference import FlagReference
from app.models.integration import Integration, IntegrationStatus, Provider
from app.models.repository import Repository
from app.models.workspace import Workspace
from app.services import audit, integrations
from app.services.code_scan import scan_tarball
from app.services.flagsmith import ClientFactory, FlagsmithError
from app.services.flagsmith_sync import sync_flagsmith
from app.services.github import GitHubAppClient, snapshot
from app.services.projects import ensure_projects


def remove(db: Session, repo: Repository) -> None:
    audit.record(db, "repository.deleted", "repository", repo.id, {"full_name": repo.full_name})
    db.delete(repo)


def sync_from_github(db: Session, ws: Workspace, make_gh, make_fs: ClientFactory) -> dict:
    """Import the installation's repositories, giving each a Flagsmith project. The caller commits."""
    with make_gh() as gh:
        imported = import_from_github(db, ws, gh)
    projects = ensure_projects(db, imported.repositories, make_fs)
    audit.record(db, "github.synced", "workspace", ws.id, {"added": imported.added, "updated": imported.updated, **projects})
    return {"repositories_added": imported.added, "repositories_updated": imported.updated,
            "repositories": sorted(r.full_name for r in imported.repositories), **projects}


def register(db: Session, *, full_name: str, default_branch: str, github_repo_id: str | None) -> Repository:
    """Add a repository by hand (not through the GitHub App)."""
    taken = select(Repository).where(Repository.full_name == full_name)
    if github_repo_id is not None:
        taken = select(Repository).where((Repository.full_name == full_name) | (Repository.github_repo_id == github_repo_id))
    if db.scalar(taken):
        raise Conflict("Repository already registered")
    repo = Repository(full_name=full_name, name=full_name.split("/", 1)[1], default_branch=default_branch,
                      github_repo_id=github_repo_id)
    db.add(repo)
    db.flush()
    audit.record(db, "repository.created", "repository", repo.id, {"full_name": repo.full_name})
    return repo


def link_project(db: Session, repo: Repository, project_id: int, integration_id: str | None,
                 make_client: ClientFactory) -> dict:
    """Link the repository to an existing Flagsmith project (the one holding its flags) and
    commit, then sync that project. A failed sync is reported; the link stays."""
    integration = (integrations.flagsmith(db, integration_id) if integration_id
                   else integrations.flagsmith_for_repository(db, repo))
    with integrations.flagsmith_session(db, integration, make_client) as client:
        projects = {int(p["id"]): p.get("name") or str(p["id"]) for p in client.list_projects()}
    name = projects.get(project_id)
    if name is None:
        raise NotFound(f"Flagsmith project {project_id} not found for this API key")
    previous = repo.flagsmith_project_id
    repo.flagsmith_project_id, repo.flagsmith_integration_id = project_id, integration.id
    audit.record(db, "repository.flagsmith_project_linked", "repository", repo.id,
                 {"from": previous, "to": project_id, "project": name})
    db.commit()
    sync, sync_error = None, None
    try:
        with integrations.flagsmith_session(db, integration, make_client) as client:
            sync = sync_flagsmith(db, integration, client)
        db.commit()
    except FlagsmithError as exc:
        sync_error = f"Linked, but the Flagsmith sync failed: {exc}"
    db.refresh(repo)
    return {"repository": repo, "flagsmith_project_name": name, "sync": sync, "sync_error": sync_error}


@dataclass
class GitHubImport:
    added: int = 0
    updated: int = 0
    repositories: list[Repository] = field(default_factory=list)


def _github_integration(db: Session, ws: Workspace) -> Integration:
    """The workspace's GitHub connection row (created on first import)."""
    integ = db.scalar(select(Integration).where(Integration.provider == Provider.GITHUB,
                                                Integration.config["installation_id"].as_string() == ws.installation_id))
    if integ is None:
        integ = Integration(provider=Provider.GITHUB, name=f"GitHub: {ws.github_account_login}",
                            config={"installation_id": ws.installation_id, "account": ws.github_account_login})
        db.add(integ)
        db.flush()
        audit.record(db, "integration.created", "integration", integ.id,
                     {"provider": Provider.GITHUB, "account": ws.github_account_login})
    return integ


def import_from_github(db: Session, ws: Workspace, gh: GitHubAppClient) -> GitHubImport:
    """Add or update every repository the workspace's GitHub App installation can see."""
    result = GitHubImport()
    for r in gh.list_installation_repos(ws.installation_id):
        repo = (db.scalar(select(Repository).where(Repository.github_repo_id == str(r["id"])))
                or db.scalar(select(Repository).where(Repository.full_name == r["full_name"])))
        if repo is None:
            repo = Repository(github_repo_id=str(r["id"]), full_name=r["full_name"])
            db.add(repo)
            result.added += 1
        else:
            result.updated += 1
        repo.github_repo_id = str(r["id"])
        repo.name = r["name"]
        repo.full_name = r["full_name"]
        if r.get("default_branch"):
            repo.default_branch = r["default_branch"]
        repo.installation_id = ws.installation_id
        result.repositories.append(repo)
    integ = _github_integration(db, ws)
    integ.status, integ.status_detail, integ.last_synced_at = IntegrationStatus.CONNECTED, None, utc_now()
    db.flush()
    return result


def scan(db: Session, repo: Repository, gh: GitHubAppClient) -> dict:
    """Download the default branch and record every place each flag's name appears."""
    # Only this repo's project flags; repos without a project are matched against all flags.
    stmt = select(Flag)
    if repo.flagsmith_project_id is not None:
        stmt = stmt.where(Flag.flagsmith_project_id == repo.flagsmith_project_id)
    by_name = {f.name: f for f in db.scalars(stmt).all()}
    snap = snapshot(gh, repo)
    result = scan_tarball(snap.tarball, list(by_name))
    db.execute(delete(FlagReference).where(FlagReference.repository_id == repo.id))
    counts: dict[str, int] = {}
    for ref in result.references:
        db.add(FlagReference(flag_id=by_name[ref.flag_name].id, repository_id=repo.id, path=ref.path,
                             line=ref.line, snippet=ref.snippet, commit_sha=snap.commit_sha))
        counts[ref.flag_name] = counts.get(ref.flag_name, 0) + 1
    repo.last_scanned_at, repo.last_scan_sha = utc_now(), snap.commit_sha
    audit.record(db, "repository.scanned", "repository", repo.id,
                 {"commit_sha": snap.commit_sha, "files_scanned": result.files_scanned, "references": counts})
    return {"repository": repo.full_name, "commit_sha": snap.commit_sha, "files_scanned": result.files_scanned,
            "references": len(result.references),
            "flags": [{"flag": n, "references": c} for n, c in sorted(counts.items())]}
