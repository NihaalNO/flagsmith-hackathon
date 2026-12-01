"""Lifecycle-engine analysis of a flag.

Runs the engine on the flag's repositories (downloaded from GitHub at their default branch
head) and stores the result. Everything the engine returns is a recommendation: nothing
here changes the flag, its lifecycle status, Flagsmith or any repository.
"""

from lifecycle_engine import ExperimentStatusInput
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.context import current_actor
from app.core.errors import DomainError
from app.models.experiment import Experiment
from app.models.flag import Flag
from app.models.flag_analysis import FlagAnalysis
from app.models.flag_environment_state import FlagEnvironmentState
from app.models.repository import Repository
from app.services import audit, engine
from app.services.github import GitHubClientFactory, GitHubError, RepoSnapshot, snapshot

MAX_REPOS_PER_ANALYSIS = 10


def repositories_for(db: Session, flag: Flag) -> tuple[list[Repository], bool]:
    """The repos whose code can evaluate this flag: those linked to the flag's Flagsmith
    project, or every GitHub-connected repo when none is linked. Returns (repos, linked)."""
    stmt = select(Repository).where(Repository.installation_id.is_not(None)).order_by(Repository.full_name)
    if flag.flagsmith_project_id is not None:
        linked = db.scalars(stmt.where(Repository.flagsmith_project_id == flag.flagsmith_project_id)).all()
        if linked:
            return list(linked), True
    return list(db.scalars(stmt).all()), False


def environment_states(db: Session, flag_id: str) -> list[FlagEnvironmentState]:
    return list(db.scalars(select(FlagEnvironmentState).where(FlagEnvironmentState.flag_id == flag_id)
                           .order_by(FlagEnvironmentState.environment_name)).all())


def _snapshots(repos: list[Repository], make_gh: GitHubClientFactory) -> tuple[list[RepoSnapshot], list[str]]:
    """Each repository is fetched on its own: one empty, deleted or no-longer-shared repo
    shouldn't sink the analysis of the others. Returns (snapshots, skipped)."""
    snapshots, skipped = [], []
    with make_gh() as gh:
        for repo in repos:
            try:
                snapshots.append(snapshot(gh, repo))
            except GitHubError as exc:
                skipped.append(f"{repo.full_name} ({repo.default_branch}): {exc}")
    if not snapshots:
        raise GitHubError("could not read any repository for this flag: " + "; ".join(skipped))
    return snapshots, skipped


def run(db: Session, flag: Flag, *, use_llm: bool, make_gh: GitHubClientFactory) -> FlagAnalysis:
    repos, linked = repositories_for(db, flag)
    if not repos:
        raise DomainError("No GitHub-connected repositories to analyze; install the GitHub App and run POST /api/github/sync")
    if len(repos) > MAX_REPOS_PER_ANALYSIS:
        raise DomainError(f"Flag maps to {len(repos)} repositories; link it to a Flagsmith project "
                          f"(at most {MAX_REPOS_PER_ANALYSIS} repositories per analysis)")
    snapshots, skipped = _snapshots(repos, make_gh)
    experiments = [ExperimentStatusInput(name=x.name, status=x.status)
                   for x in db.scalars(select(Experiment).where(Experiment.flag_id == flag.id)).all()]
    result = engine.analyze_flag(flag, snapshots, states=environment_states(db, flag.id), experiments=experiments,
                                 use_llm=use_llm)
    if not linked:
        result["data_notes"].insert(0, "no repository is linked to this flag's Flagsmith project, so every connected "
                                       "repository was analyzed; link the right one on the Repositories page")
    result["data_notes"].extend(f"repository skipped, couldn't be read from GitHub: {s}" for s in skipped)
    row = FlagAnalysis(flag_id=flag.id, result=result, created_by=current_actor.get(), **engine.summarize(result))
    db.add(row)
    db.flush()
    audit.record(db, "flag.analyzed", "flag", flag.id, {
        "analysis_id": row.id, "stale_status": row.stale_status, "suggested_state": row.suggested_state,
        "repositories": result["repositories"]})
    return row


def latest(db: Session, flag_id: str) -> FlagAnalysis | None:
    return db.scalars(select(FlagAnalysis).where(FlagAnalysis.flag_id == flag_id)
                      .order_by(FlagAnalysis.created_at.desc()).limit(1)).first()


def history(db: Session, flag_id: str, limit: int = 50) -> list[FlagAnalysis]:
    return list(db.scalars(select(FlagAnalysis).where(FlagAnalysis.flag_id == flag_id)
                           .order_by(FlagAnalysis.created_at.desc()).limit(limit)).all())


def latest_per_flag(db: Session) -> list[FlagAnalysis]:
    newest = (select(FlagAnalysis.flag_id, func.max(FlagAnalysis.created_at).label("at"))
              .group_by(FlagAnalysis.flag_id).subquery())
    return list(db.scalars(select(FlagAnalysis).join(
        newest, (FlagAnalysis.flag_id == newest.c.flag_id) & (FlagAnalysis.created_at == newest.c.at))).all())
