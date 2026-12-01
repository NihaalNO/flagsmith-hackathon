"""Bridge to the lifecycle engine (services/lifecycle-engine).

Maps what the backend stores (flags, synced environment states, experiments) to the
engine's inputs, runs a flag through the engine's pipeline (`FlagCase`) and returns plain
JSON for storage. The engine is stateless; nothing here writes to the database.

The Flagsmith sync supplies every environment's state (overrides, splits, last modified),
creation date, tags, owners and archived status. Still missing: Flagsmith change history,
evaluation analytics and owner confirmations, so stale detection reports those as missing
evidence; it never treats missing evidence as safety.
"""

from __future__ import annotations

import json
from contextlib import ExitStack
from typing import Any

from lifecycle_engine import (
    ENGINE_VERSION,
    CodebaseSnapshot,
    CodeIntelligence,
    EnvironmentFlagState,
    ExperimentDesign,
    ExperimentStatusInput,
    FeatureType,
    FlagCase,
    FlagConfiguration,
    FlagLifecycle,
    LifecycleState,
    LLMProvider,
    ReferenceClassification,
    VariantInput,
    analyze_experiment,
    provider_from_config,
    tarball_checkout,
)

from app.core.config import settings
from app.core.errors import Unavailable
from app.models.flag import Flag
from app.models.flag_environment_state import FlagEnvironmentState
from app.services.github import RepoSnapshot


def llm_provider() -> LLMProvider | None:
    """The configured LLM provider (FLAGPILOT_LLM_* settings), or None when none is set."""
    kind = settings.flagpilot_llm_provider
    groq_key = settings.groq_api_key if kind.strip().lower() == "groq" else ""
    try:
        return provider_from_config(kind, model=settings.flagpilot_llm_model, base_url=settings.flagpilot_llm_base_url,
                                    api_key=settings.flagpilot_llm_api_key or groq_key,
                                    json_mode=settings.flagpilot_llm_json_mode,
                                    max_budget_usd=settings.flagpilot_llm_max_budget_usd)
    except ValueError as exc:
        raise Unavailable(f"LLM provider misconfigured: {exc}") from exc


def llm_label(provider: LLMProvider) -> str:
    """`provider:model` (just the provider when it has no model name)."""
    return f"{provider.name}:{getattr(provider, 'model', '') or ''}".rstrip(":")


def _engine_value(value):
    """Engine values are scalars; structured remote-config values are passed as JSON text."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return json.dumps(value, sort_keys=True)


def flag_configuration(flag: Flag, states: list[FlagEnvironmentState]) -> tuple[FlagConfiguration, list[str]]:
    """Map a backend Flag (and its synced environment states) to the engine's FlagConfiguration.

    Returns the configuration and notes on data that is approximated or missing, so the
    analysis result says what the evidence is based on."""
    notes: list[str] = []
    environments = []
    for st in sorted(states, key=lambda x: x.environment_name.lower()):
        if st.identity_overrides is None:
            notes.append(f"identity overrides in '{st.environment_name}' are not reported by Flagsmith "
                         "(Edge project); treated as none")
        environments.append(EnvironmentFlagState(
            environment=st.environment_name, is_production=settings.is_production(st.environment_name),
            enabled=bool(st.enabled), value=_engine_value(st.value), segment_overrides=st.segment_overrides or 0,
            identity_overrides=st.identity_overrides or 0, percentage_allocation=st.percentage_allocation,
            updated_at=st.last_modified_at))
    if states and not any(e.is_production for e in environments):
        notes.append("no synced environment matches PRODUCTION_ENVIRONMENT_NAMES "
                     f"({', '.join(sorted(settings.production_environment_list))}); production state is unknown")
    if not states and flag.environment:
        notes.append("per-environment state not synced yet; using the single mirrored environment "
                     "(run the Flagsmith sync)")
        environments.append(EnvironmentFlagState(environment=flag.environment,
                                                 is_production=settings.is_production(flag.environment),
                                                 enabled=bool(flag.enabled), updated_at=flag.updated_at))
    elif not states:
        notes.append("no Flagsmith environment state available for this flag")
    if flag.flagsmith_created_at is None:
        notes.append("Flagsmith creation date unknown; using the FlagPilot record's creation date")
    notes.append("Flagsmith change history and evaluation analytics are not synced yet")
    owners = ([flag.owner] if flag.owner else []) + [f"flagsmith-user:{i}" for i in (flag.flagsmith_owner_ids or [])]
    config = FlagConfiguration(
        flag_name=flag.name,
        project=flag.project_name or (str(flag.flagsmith_project_id) if flag.flagsmith_project_id is not None else "default"),
        flagsmith_feature_id=int(flag.flagsmith_id) if flag.flagsmith_id and flag.flagsmith_id.isdigit() else None,
        description=flag.description,
        created_at=flag.flagsmith_created_at or flag.created_at,
        owners=owners,
        tags=list(flag.flagsmith_tags or []),
        is_archived=bool(flag.is_archived_in_flagsmith),
        feature_type=FeatureType.MULTIVARIATE if flag.is_multivariate else FeatureType.STANDARD,
        environments=environments,
        data_source="flagsmith-sync" if states else "flagpilot-backend",
        fetched_at=max(st.synced_at for st in states) if states else flag.updated_at,
    )
    return config, notes


def analyze_flag(flag: Flag, repos: list[RepoSnapshot], *, states: list[FlagEnvironmentState],
                 experiments: list[ExperimentStatusInput], use_llm: bool = True) -> dict[str, Any]:
    """Run the engine's pipeline for one flag over the given repository snapshots.
    Returns JSON-ready data (the stored `FlagAnalysis.result`)."""
    config, data_notes = flag_configuration(flag, states)
    lifecycle = FlagLifecycle(flag_id=flag.id, flag_name=flag.name, state=LifecycleState(flag.lifecycle_status),
                              created_at=flag.created_at, updated_at=flag.lifecycle_changed_at)
    provider = llm_provider() if use_llm else None
    with ExitStack() as stack:
        targets = [stack.enter_context(tarball_checkout(r.full_name, r.tarball)) for r in repos]
        case = FlagCase(CodeIntelligence(CodebaseSnapshot(targets)), flag.name, config=config, lifecycle=lifecycle)
        patch = case.patch()
        plan = case.plan(provider, patch)
        verdict = case.verdict(provider, experiments)
        evaluation = case.lifecycle_evaluation()
        scan_errors = [e.model_dump(mode="json") for e in case.scan_errors]
    return {
        "engine_version": ENGINE_VERSION,
        "repositories": [{"full_name": r.full_name, "commit_sha": r.commit_sha} for r in repos],
        "flag_configuration": config.model_dump(mode="json"),
        "analysis": case.analysis.model_dump(mode="json"),
        "stale_finding": case.stale.model_dump(mode="json"),
        "lifecycle_evaluation": evaluation.model_dump(mode="json"),
        "cleanup_plan": plan.model_dump(mode="json"),
        "patch": patch.model_dump(mode="json") if patch is not None else None,
        "verdict": verdict.model_dump(mode="json"),
        "scan_errors": scan_errors,
        "data_notes": data_notes,
    }


def summarize(result: dict[str, Any]) -> dict[str, Any]:
    """The columns stored next to an analysis result (see FlagAnalysis)."""
    stale, plan, verdict = result["stale_finding"], result["cleanup_plan"], result["verdict"]
    refs = result["analysis"]["references"]
    return {
        "engine_version": result["engine_version"],
        "stale_status": stale["status"],
        "stale_confidence": stale["confidence"],
        "cleanup_direction": stale["cleanup_direction"],
        "suggested_state": result["lifecycle_evaluation"]["suggested_state"],
        "recommended_action": plan["recommended_action"],
        "confirmed_references": sum(r["classification"] == ReferenceClassification.CONFIRMED for r in refs),
        "potential_references": sum(r["classification"] == ReferenceClassification.POTENTIAL for r in refs),
        "dynamic_references": len(result["analysis"]["unresolved_dynamic_references"]),
        "llm_status": plan["llm"]["status"],
        "activity": verdict["activity"],
        "usefulness": verdict["usefulness"],
        "verdict_confidence": verdict["confidence"],
    }


def experiment_results(variants: list[dict], counts: dict[str, tuple[int, int]], *, minimum_detectable_effect: float,
                       alpha: float) -> dict:
    """Run the engine's A/B statistics. `counts` maps variant key -> (exposures, conversions)."""
    inputs = [VariantInput(key=v["key"], is_control=bool(v.get("is_control")), expected_share=v.get("expected_share"),
                           exposures=counts.get(v["key"], (0, 0))[0], conversions=counts.get(v["key"], (0, 0))[1])
              for v in variants]
    design = ExperimentDesign(minimum_detectable_effect=minimum_detectable_effect, alpha=alpha)
    return analyze_experiment(inputs, design).model_dump(mode="json")
