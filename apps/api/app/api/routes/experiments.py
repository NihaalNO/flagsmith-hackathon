"""A/B experiments on flags (see services/experiments.py)."""

from fastapi import APIRouter, Body, Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import get_or_404
from app.models.experiment import Experiment
from app.models.flag import Flag
from app.models.repository import Repository
from app.schemas.experiment import (
    ConcludeRequest,
    ExperimentCreate,
    ExperimentEvents,
    ExperimentEventsResult,
    ExperimentResponse,
    ExperimentUpdate,
    ExperimentWithKey,
    LaunchRequest,
    LaunchResult,
    ProposalsResponse,
    ProposeRequest,
)
from app.services import experiments
from app.services.flagsmith import ClientFactory, get_flagsmith_client_factory
from app.services.github import GitHubClientFactory, get_github_client_factory, require_app_access

router = APIRouter(tags=["Experiments"])
# Called by your application with the experiment's key; no user sign-in.
events_router = APIRouter(tags=["Experiments"])


def _experiment(db: Session, experiment_id: str) -> Experiment:
    return get_or_404(db, Experiment, experiment_id, "Experiment")


def _saved(db: Session, exp: Experiment, key: str | None = None) -> dict:
    db.commit()
    db.refresh(exp)
    return experiments.response(db, exp, key)


@router.post("/flags/{flag_id}/experiments", response_model=ExperimentWithKey, status_code=201,
             summary="Create an A/B experiment on a flag (draft)")
def create_experiment(flag_id: str, payload: ExperimentCreate, db: Session = Depends(get_db)):
    exp, key = experiments.create_on_flag(db, get_or_404(db, Flag, flag_id, "Flag"), payload)
    return _saved(db, exp, key)


@router.get("/experiments", response_model=list[ExperimentResponse], summary="All experiments, newest first")
def list_experiments(db: Session = Depends(get_db)):
    rows = db.scalars(select(Experiment).order_by(Experiment.created_at.desc())).all()
    return [experiments.response(db, e) for e in rows]


@router.get("/flags/{flag_id}/experiments", response_model=list[ExperimentResponse], summary="Experiments on a flag")
def flag_experiments(flag_id: str, db: Session = Depends(get_db)):
    get_or_404(db, Flag, flag_id, "Flag")
    rows = db.scalars(select(Experiment).where(Experiment.flag_id == flag_id).order_by(Experiment.created_at.desc())).all()
    return [experiments.response(db, e) for e in rows]


@router.get("/experiments/{experiment_id}", response_model=ExperimentResponse, summary="An experiment with live results")
def get_experiment(experiment_id: str, db: Session = Depends(get_db)):
    return experiments.response(db, _experiment(db, experiment_id))


@router.patch("/experiments/{experiment_id}", response_model=ExperimentResponse)
def update_experiment(experiment_id: str, payload: ExperimentUpdate, db: Session = Depends(get_db)):
    exp = _experiment(db, experiment_id)
    experiments.update(db, exp, payload.model_dump(exclude_unset=True))
    return _saved(db, exp)


@router.post("/experiments/{experiment_id}/start", response_model=ExperimentResponse,
             summary="Start (or resume) collecting events. Doesn't change Flagsmith.")
def start_experiment(experiment_id: str, db: Session = Depends(get_db)):
    exp = _experiment(db, experiment_id)
    experiments.start(db, exp)
    return _saved(db, exp)


@router.post("/experiments/{experiment_id}/stop", response_model=ExperimentResponse, summary="Stop collecting events")
def stop_experiment(experiment_id: str, db: Session = Depends(get_db)):
    exp = _experiment(db, experiment_id)
    experiments.stop(db, exp)
    return _saved(db, exp)


@router.post("/experiments/{experiment_id}/conclude", response_model=ExperimentResponse,
             summary="Record the decision. Rolling the winner out in Flagsmith is up to you.")
def conclude_experiment(experiment_id: str, payload: ConcludeRequest, db: Session = Depends(get_db)):
    exp = _experiment(db, experiment_id)
    experiments.conclude(db, exp, payload.winner, payload.note)
    return _saved(db, exp)


@router.post("/experiments/{experiment_id}/rotate-key", response_model=ExperimentWithKey,
             summary="Replace the event key (the old one stops working)")
def rotate_key(experiment_id: str, db: Session = Depends(get_db)):
    exp = _experiment(db, experiment_id)
    key = experiments.rotate_key(db, exp)
    return _saved(db, exp, key)


@router.delete("/experiments/{experiment_id}", status_code=204)
def delete_experiment(experiment_id: str, db: Session = Depends(get_db)):
    experiments.delete(db, _experiment(db, experiment_id))
    db.commit()


@router.post("/repositories/{repository_id}/experiment-proposals", response_model=ProposalsResponse,
             summary="Ask the LLM which A/B experiments to run in a repository (creates nothing)")
def propose_experiments(repository_id: str, payload: ProposeRequest = Body(default_factory=ProposeRequest),
                        db: Session = Depends(get_db),
                        make_gh: GitHubClientFactory = Depends(get_github_client_factory)):
    repo = get_or_404(db, Repository, repository_id, "Repository")
    result = experiments.propose(db, repo, payload.focus, make_gh)
    db.commit()
    return result


@router.post("/repositories/{repository_id}/experiments/launch", response_model=LaunchResult, status_code=201,
             summary="Create each proposal's multivariate flag in Flagsmith and its experiment")
def launch_experiments(repository_id: str, payload: LaunchRequest, db: Session = Depends(get_db),
                       make_fs: ClientFactory = Depends(get_flagsmith_client_factory)):
    repo = get_or_404(db, Repository, repository_id, "Repository")
    require_app_access(repo)
    return experiments.launch(db, repo, payload, make_fs)


@events_router.post("/experiments/{experiment_id}/events", response_model=ExperimentEventsResult,
                    summary="Report exposures and conversions (send from your server; up to 1000 per call)")
def ingest_events(experiment_id: str, payload: ExperimentEvents, db: Session = Depends(get_db),
                  x_experiment_key: str | None = Header(default=None)):
    return experiments.ingest(db, experiments.authenticate(db, experiment_id, x_experiment_key), payload)
