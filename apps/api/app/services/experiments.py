"""A/B experiments on flags.

Two ways in:
- On an existing multivariate flag: the split stays in Flagsmith (FlagPilot only reads it).
- From a repository: the LLM proposes experiments from the code, a person picks them, and
  launching creates each multivariate flag (with an even split) in the repository's
  Flagsmith project, then creates and starts the experiment.
FlagPilot tracks the exposures and conversions the app reports and computes the
statistics with the lifecycle engine.
"""

import hashlib
import hmac
import json
import re
import secrets

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import current_actor
from app.core.errors import Conflict, DomainError, Invalid, Unauthorized, Unavailable, UpstreamFailed
from app.models.base import utc_now
from app.models.experiment import CONTROL_KEY, Experiment, ExperimentStatus, ExperimentSubject
from app.models.flag import MULTIVARIATE, Flag
from app.models.repository import Repository
from app.schemas.experiment import (
    KEY_CHARS,
    ExperimentAction,
    ExperimentCreate,
    ExperimentEvents,
    ExperimentProposal,
    ExperimentResponse,
    LaunchRequest,
)
from app.services import audit, engine, experiment_planner, flags, integrations
from app.services.flagsmith import ClientFactory, multivariate_options
from app.services.github import GitHubClientFactory, snapshot
from app.services.projects import ensure_projects

S = ExperimentStatus

# What a person may do with an experiment in each status.
ACTIONS: dict[ExperimentStatus, list[ExperimentAction]] = {
    S.DRAFT: ["start", "rotate-key", "delete"],
    S.RUNNING: ["stop", "rotate-key"],
    S.STOPPED: ["start", "conclude", "rotate-key", "delete"],
    S.CONCLUDED: ["delete"],
}


def _require(exp: Experiment, action: str, why: str) -> None:
    if action not in ACTIONS[S(exp.status)]:
        raise Conflict(why.format(status=exp.status))


# --- keys ----------------------------------------------------------------------------------

def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _new_key(exp: Experiment) -> str:
    key = "fpx_" + secrets.token_urlsafe(32)
    exp.ingest_key_hash = _hash_key(key)
    return key


def _subject_hash(experiment_id: str, subject_id: str) -> str:
    return hashlib.sha256(f"{experiment_id}:{subject_id}".encode()).hexdigest()


def ingest_example(exp: Experiment, flag_name: str | None, key: str) -> str:
    """How the app reads the flag and reports events with this experiment's key."""
    mapping = {str(v["name"]): v["key"] for v in exp.variants if not v.get("is_control") and v.get("name")}
    variant = next((v["key"] for v in exp.variants if not v.get("is_control")), CONTROL_KEY)
    read = ""
    if flag_name and mapping:
        cases = "\n".join(f"  {json.dumps(value)}: {json.dumps(k)}," for value, k in mapping.items())
        read = (f'// Where the choice is made: map the flag value to the variant key you report\n'
                f'const value = flagsmith.getValue("{flag_name}");\n'
                f'const variant = ({{\n{cases}\n}})[value] ?? "{CONTROL_KEY}";\n\n')
    return (f'{read}POST /api/experiments/{exp.id}/events\nX-Experiment-Key: {key}\nContent-Type: application/json\n\n'
            f'{{"events": [{{"type": "exposure", "subject_id": "user-123", "variant": "{variant}"}},\n'
            f'            {{"type": "conversion", "subject_id": "user-123"}}]}}')


# --- variants ------------------------------------------------------------------------------

def _slug(value) -> str:
    """A variant key from a flag value (KEY_PATTERN's characters only)."""
    s = re.sub(rf"[^{KEY_CHARS}]+", "-", str(value)).strip("-")[:100]
    return s or "variant"


def variant(key: str, name, *, control: bool, share: float | None, option_id: int | None) -> dict:
    """One stored variant (Experiment.variants)."""
    return {"key": key, "name": None if name is None else str(name), "is_control": control,
            "expected_share": share, "flagsmith_option_id": option_id}


def variants_from_flagsmith(flag: Flag) -> list[dict]:
    """Control = the flag's own value; one variant per Flagsmith multivariate option."""
    options = flag.flagsmith_variants or []
    if not options:
        raise DomainError(f"'{flag.name}' has no multivariate options in Flagsmith (run a Flagsmith sync, "
                          "or add variants in Flagsmith); otherwise pass `variants` explicitly")
    taken = {CONTROL_KEY}
    out = []
    for o in options:
        key = _slug(o.get("value")) if o.get("value") not in (None, "") else f"option-{o.get('option_id')}"
        base, n = key, 2
        while key in taken:
            key, n = f"{base}-{n}", n + 1
        taken.add(key)
        out.append(variant(key, o.get("value"), control=False, share=float(o.get("default_allocation") or 0),
                           option_id=o.get("option_id")))
    control_share = max(0.0, 100.0 - sum(v["expected_share"] for v in out))
    return [variant(CONTROL_KEY, "Control (the flag's own value)", control=True, share=control_share, option_id=None),
            *out]


def validate_variants(variants: list[dict]) -> list[dict]:
    keys = [v["key"] for v in variants]
    if len(variants) < 2:
        raise Invalid("An experiment needs at least two variants")
    if sum(1 for v in variants if v.get("is_control")) != 1:
        raise Invalid("Exactly one variant must be the control (is_control: true)")
    if len(set(keys)) != len(keys):
        raise Invalid("Variant keys must be unique")
    shares = [v.get("expected_share") for v in variants]
    if all(s is not None for s in shares) and abs(sum(shares) - 100) > 0.5:
        raise Invalid(f"Planned traffic shares must add up to 100% (they add up to {sum(shares):g}%)")
    return variants


# --- reading -------------------------------------------------------------------------------

def results(db: Session, exp: Experiment) -> dict:
    rows = db.execute(select(ExperimentSubject.variant, func.count(ExperimentSubject.id),
                             func.count(ExperimentSubject.converted_at))
                      .where(ExperimentSubject.experiment_id == exp.id).group_by(ExperimentSubject.variant)).all()
    counts = {v: (int(n), int(c)) for v, n, c in rows}
    return engine.experiment_results(exp.variants, counts, minimum_detectable_effect=exp.minimum_detectable_effect,
                                     alpha=exp.alpha)


def response(db: Session, exp: Experiment, key: str | None = None) -> dict:
    """The API's view of an experiment: its fields, flag name, live results and allowed
    actions, plus the event key and example when one was just issued."""
    flag = db.get(Flag, exp.flag_id)
    data = {**ExperimentResponse.model_validate(exp).model_dump(exclude={"flag_name", "results", "actions"}),
            "flag_name": flag.name if flag else None, "results": results(db, exp), "actions": ACTIONS[S(exp.status)]}
    if key is not None:
        data.update(ingest_key=key, ingest_example=ingest_example(exp, data["flag_name"], key))
    return data


# --- writing -------------------------------------------------------------------------------

def create(db: Session, flag: Flag, *, name: str, variants: list[dict], primary_metric: str,
           hypothesis: str | None = None, environment_name: str | None = None,
           minimum_detectable_effect: float = 0.1, alpha: float = 0.05, start: bool = False,
           audit_details: dict | None = None) -> tuple[Experiment, str]:
    """A new experiment (a draft, or running when `start`) and its event key."""
    exp = Experiment(flag_id=flag.id, name=name, hypothesis=hypothesis, primary_metric=primary_metric,
                     environment_name=environment_name, variants=validate_variants(variants),
                     minimum_detectable_effect=minimum_detectable_effect, alpha=alpha,
                     status=S.RUNNING if start else S.DRAFT, started_at=utc_now() if start else None,
                     created_by=current_actor.get())
    key = _new_key(exp)
    db.add(exp)
    db.flush()
    audit.record(db, "experiment.created", "experiment", exp.id,
                 {"flag": flag.name, "name": exp.name, "variants": [v["key"] for v in exp.variants],
                  "started": start, **(audit_details or {})})
    return exp, key


def create_on_flag(db: Session, flag: Flag, payload: ExperimentCreate) -> tuple[Experiment, str]:
    """An experiment on an existing flag: the variants given, else the flag's options in Flagsmith."""
    variants = ([v.model_dump() for v in payload.variants] if payload.variants else variants_from_flagsmith(flag))
    return create(db, flag, name=payload.name, variants=variants, primary_metric=payload.primary_metric,
                  hypothesis=payload.hypothesis, environment_name=payload.environment_name or flag.environment,
                  minimum_detectable_effect=payload.minimum_detectable_effect, alpha=payload.alpha)


def update(db: Session, exp: Experiment, changes: dict) -> None:
    design = {"primary_metric", "environment_name", "variants", "minimum_detectable_effect", "alpha"} & set(changes)
    if design and exp.status != S.DRAFT:
        raise Conflict(f"{', '.join(sorted(design))} can only change while the experiment is a draft")
    if "variants" in changes:
        changes["variants"] = validate_variants(changes["variants"])
    for k, v in changes.items():
        setattr(exp, k, v)
    if changes:
        audit.record(db, "experiment.updated", "experiment", exp.id, {"fields": sorted(changes)})


def start(db: Session, exp: Experiment) -> None:
    _require(exp, "start", "Can't start an experiment that is {status}")
    validate_variants(exp.variants)
    exp.status, exp.started_at, exp.stopped_at = S.RUNNING, exp.started_at or utc_now(), None
    audit.record(db, "experiment.started", "experiment", exp.id, {})


def stop(db: Session, exp: Experiment) -> None:
    _require(exp, "stop", "Can't stop an experiment that is {status}")
    exp.status, exp.stopped_at = S.STOPPED, utc_now()
    audit.record(db, "experiment.stopped", "experiment", exp.id, {})


def conclude(db: Session, exp: Experiment, winner: str | None, note: str | None) -> None:
    _require(exp, "conclude", "Stop the experiment before concluding it")
    if winner is not None and winner not in {v["key"] for v in exp.variants}:
        raise Invalid(f"'{winner}' is not a variant of this experiment")
    exp.status, exp.winner, exp.conclusion_note, exp.concluded_at = S.CONCLUDED, winner, note, utc_now()
    engine_view = results(db, exp)
    audit.record(db, "experiment.concluded", "experiment", exp.id, {
        "winner": winner, "engine_decision": engine_view.get("decision"), "engine_winner": engine_view.get("winner")})


def rotate_key(db: Session, exp: Experiment) -> str:
    _require(exp, "rotate-key", "A {status} experiment accepts no events, so it has no key to replace")
    key = _new_key(exp)
    audit.record(db, "experiment.key_rotated", "experiment", exp.id, {})
    return key


def delete(db: Session, exp: Experiment) -> None:
    _require(exp, "delete", "Stop the experiment before deleting it")
    audit.record(db, "experiment.deleted", "experiment", exp.id, {"name": exp.name})
    db.delete(exp)


# --- AI-proposed experiments on a repository -----------------------------------------------

def propose(db: Session, repo: Repository, focus: str | None, make_gh: GitHubClientFactory) -> dict:
    provider = engine.llm_provider()
    if provider is None:
        raise Unavailable("No LLM configured (set FLAGPILOT_LLM_PROVIDER on the API)")
    with make_gh() as gh:
        snap = snapshot(gh, repo)
    taken = set(db.scalars(select(Flag.name)).all())
    proposals = experiment_planner.propose(provider, repo.full_name, snap.tarball, taken, focus)
    if not proposals:
        raise Invalid("The LLM found nothing worth testing in this repository's code; try a focus (e.g. 'signup page')")
    audit.record(db, "experiment.proposed", "repository", repo.id,
                 {"commit_sha": snap.commit_sha, "flags": [p["flag_name"] for p in proposals]})
    return {"repository": repo.full_name, "commit_sha": snap.commit_sha, "llm": engine.llm_label(provider),
            "proposals": proposals}


def _repository_project(db: Session, repo: Repository, make_fs: ClientFactory) -> int:
    """The repository's Flagsmith project: link one named after the repo, or create one."""
    if repo.flagsmith_project_id is None:
        result = ensure_projects(db, [repo], make_fs)
        if repo.flagsmith_project_id is None:
            detail = "; ".join(result["project_errors"]) or "no Flagsmith connection"
            raise DomainError(f"{repo.full_name} has no Flagsmith project ({detail}). "
                              "Choose its project on the Repositories page.")
        db.commit()  # keep the link even if every launch below fails
    return int(repo.flagsmith_project_id)


def _proposal_variants(prop: ExperimentProposal, option_ids: dict) -> list[dict]:
    """The experiment's variants for a proposal: the control, then each variant with its share."""
    control_share, shares = experiment_planner.even_split(len(prop.variants))
    return validate_variants([
        variant(prop.control.key, prop.control.value, control=True, share=control_share, option_id=None),
        *(variant(v.key, v.value, control=False, share=s, option_id=option_ids.get(v.value))
          for v, s in zip(prop.variants, shares))])


def _check_proposal(db: Session, prop: ExperimentProposal, project_id: int) -> None:
    """Everything that can reject a proposal, checked before anything is created in Flagsmith."""
    flags.ensure_name_free(db, prop.flag_name, project_id)
    values = [prop.control.value, *(v.value for v in prop.variants)]
    if len(set(values)) != len(values):
        raise Invalid("the control and the variants need different values")
    _proposal_variants(prop, {})


def _launch_one(db: Session, fs, repo: Repository, integration_id: str, project_id: int, prop: ExperimentProposal,
                payload: LaunchRequest) -> dict:
    _check_proposal(db, prop, project_id)
    shares = experiment_planner.even_split(len(prop.variants))[1]
    description = (prop.hypothesis or prop.title)[:Flag.description.type.length]
    feature = fs.create_multivariate_feature(project_id, prop.flag_name, control_value=prop.control.value,
                                             options=[(v.value, s) for v, s in zip(prop.variants, shares)],
                                             description=description)
    if feature.get("multivariate_options") is None:
        feature = fs.get_feature(project_id, feature["id"])
    options = multivariate_options(feature) or []
    flag = flags.add(db, name=prop.flag_name, flagsmith_project_id=project_id, description=description,
                     flagsmith_id=str(feature["id"]), integration_id=integration_id, project_name=repo.full_name,
                     enabled=True, flagsmith_type=MULTIVARIATE, flagsmith_variants=options)
    exp, key = create(db, flag, name=prop.title,
                      variants=_proposal_variants(prop, {o["value"]: o["option_id"] for o in options}),
                      primary_metric=prop.primary_metric, hypothesis=prop.hypothesis or None,
                      minimum_detectable_effect=payload.minimum_detectable_effect, start=payload.start,
                      audit_details={"from_repository": repo.full_name})
    db.commit()
    db.refresh(exp)
    return response(db, exp, key)


def launch(db: Session, repo: Repository, payload: LaunchRequest, make_fs: ClientFactory) -> dict:
    """Create each proposal's multivariate flag in Flagsmith, then its flag and experiment
    here. Each proposal is checked before anything is created for it, and each launched
    experiment is committed on its own, so one failure doesn't undo or hide the others."""
    project_id = _repository_project(db, repo, make_fs)
    integration = integrations.flagsmith_for_repository(db, repo)
    launched, failures = [], []
    with make_fs(integration) as fs:
        for prop in payload.proposals:
            try:
                launched.append(_launch_one(db, fs, repo, integration.id, project_id, prop, payload))
            except DomainError as exc:  # includes FlagsmithError
                db.rollback()
                failures.append((prop.flag_name, exc))
    errors = [f"{name}: {exc.detail}" for name, exc in failures]
    if not launched:
        reason = "Nothing was launched: " + "; ".join(errors)
        kinds = {type(e) for _, e in failures}
        if len(kinds) == 1:
            raise kinds.pop()(reason)  # every proposal failed the same way: keep that status
        raise UpstreamFailed(reason) if any(e.status >= 500 for _, e in failures) else DomainError(reason)
    return {"launched": launched, "errors": errors}


# --- event ingestion (the customer's app, authenticated with the experiment key) ------------

def authenticate(db: Session, experiment_id: str, key: str | None) -> Experiment:
    """The experiment this key belongs to. The events route has no workspace context, so this
    lookup is unscoped; unknown ids and wrong keys get the same answer."""
    exp = db.get(Experiment, experiment_id)
    if exp is None or not key or not hmac.compare_digest(_hash_key(key), exp.ingest_key_hash):
        raise Unauthorized("Unknown experiment or wrong X-Experiment-Key")
    if exp.status != S.RUNNING:
        raise Conflict(f"Experiment is {exp.status}; events are accepted only while it is running")
    return exp


def ingest(db: Session, exp: Experiment, payload: ExperimentEvents) -> dict:
    """Record the events and commit. A concurrent request inserting the same new subject
    makes the commit fail; the batch is then applied once more against what it inserted."""
    for attempt in range(2):
        try:
            result = _apply_events(db, exp, payload)
            db.commit()
            return result
        except IntegrityError:
            db.rollback()
            if attempt:
                raise Conflict("Concurrent events for the same subjects; retry")


def _apply_events(db: Session, exp: Experiment, payload: ExperimentEvents) -> dict:
    variants = {v["key"] for v in exp.variants}
    hashes = {e.subject_id: _subject_hash(exp.id, e.subject_id) for e in payload.events}
    existing = {s.subject_hash: s for s in db.scalars(select(ExperimentSubject).where(
        ExperimentSubject.experiment_id == exp.id, ExperimentSubject.subject_hash.in_(set(hashes.values())))).all()}
    stats = {"accepted_exposures": 0, "accepted_conversions": 0, "duplicates": 0, "not_exposed": 0,
             "variant_conflicts": 0, "unknown_variants": 0}
    now = utc_now()
    for event in payload.events:
        h = hashes[event.subject_id]
        subject = existing.get(h)
        if event.type == "exposure":
            if event.variant is None or event.variant not in variants:
                stats["unknown_variants"] += 1
            elif subject is None:
                # No workspace context here: the subject takes its experiment's workspace.
                subject = ExperimentSubject(experiment_id=exp.id, subject_hash=h, variant=event.variant,
                                            exposed_at=now, workspace_id=exp.workspace_id)
                db.add(subject)
                existing[h] = subject
                stats["accepted_exposures"] += 1
            elif subject.variant != event.variant:
                stats["variant_conflicts"] += 1
            else:
                stats["duplicates"] += 1
        elif subject is None:
            stats["not_exposed"] += 1
        elif event.variant is not None and event.variant != subject.variant:
            stats["variant_conflicts"] += 1
        elif subject.converted_at is not None:
            stats["duplicates"] += 1
        else:
            subject.converted_at = now
            stats["accepted_conversions"] += 1
    return stats
