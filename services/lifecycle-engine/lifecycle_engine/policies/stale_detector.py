"""Module 4 — deterministic, evidence-based stale flag detection.

The detector accumulates weighted evidence for and against staleness, records what
evidence is missing, and applies *blockers* that cap the strongest status that may
be recommended. It never produces a deletion decision.

Safety properties (tested):
  * zero code references alone never yields READY_FOR_CLEANUP or SAFE_TO_RETIRE;
  * 100% rollout alone never yields READY_FOR_CLEANUP;
  * unresolved dynamic references cap the status at POTENTIALLY_STALE;
  * SAFE_TO_RETIRE requires a lifecycle history with verified + merged cleanup.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from ..schemas.analysis import FlagAnalysisReport
from ..schemas.common import EvidenceDirection as D, stable_id, utcnow
from ..schemas.discovery import ReferenceClassification, UsageType
from ..schemas.flags import ConsumerCoverage, FlagConfiguration
from ..schemas.lifecycle import EvidenceKind, FlagLifecycle, LifecycleState
from ..schemas.stale import (
    Blocker,
    BlockerKind as B,
    CleanupDirection,
    EvidenceItem,
    MissingEvidence,
    StaleFlagFinding,
    StalePolicy,
    StaleSignal as K,
    StaleStatus,
)

ACTIVE_LIFECYCLE = {LifecycleState.CREATED, LifecycleState.IN_DEVELOPMENT, LifecycleState.TESTING, LifecycleState.ROLLING_OUT}
INSUFFICIENT_CONFIDENCE = 0.2


class _Acc:
    def __init__(self, flag_name: str, policy: StalePolicy):
        self.flag_name = flag_name
        self.policy = policy
        self.items: list[EvidenceItem] = []
        self.missing: list[MissingEvidence] = []
        self.blockers: list[Blocker] = []
        self.uncertainty: list[str] = []

    def add(self, kind: K, source: str, description: str, direction: D = D.NEUTRAL, weight: float = 0.0,
            value=None, observed_at=None):
        """Record evidence; `weight` is the policy weight of this signal (unsigned)."""
        signed = weight if direction == D.SUPPORTS else (-weight if direction == D.OPPOSES else 0.0)
        self.items.append(EvidenceItem(
            id=stable_id("ev", self.flag_name, kind.value, description, length=12), kind=kind, source=source,
            description=description, direction=direction, weight=round(signed, 3), value=value, observed_at=observed_at))

    def miss(self, kind: K, description: str, blocks: list[StaleStatus]):
        self.missing.append(MissingEvidence(kind=kind, description=description, blocks=blocks))

    def block(self, kind: B, description: str, cap: StaleStatus):
        self.blockers.append(Blocker(kind=kind, description=description, caps_status_at=cap))

    @property
    def score(self) -> float:
        return round(sum(i.weight for i in self.items), 3)


class StaleFlagDetector:
    def __init__(self, policy: StalePolicy | None = None):
        self.policy = policy or StalePolicy()

    def evaluate(
        self,
        flag_name: str,
        *,
        config: FlagConfiguration | None,
        analysis: FlagAnalysisReport | None,
        lifecycle: FlagLifecycle | None = None,
        coverage: ConsumerCoverage | None = None,
        now: datetime | None = None,
    ) -> StaleFlagFinding:
        now = now or utcnow()
        p = self.policy
        w = p.weights
        acc = _Acc(flag_name, p)
        R, P = StaleStatus.READY_FOR_CLEANUP, StaleStatus.POTENTIALLY_STALE
        hard_not_stale = False
        direction = CleanupDirection.UNDETERMINED
        inline_value = None

        # ---------------- Flagsmith configuration ----------------
        if config is None:
            acc.miss(K.FLAG_CONFIGURATION, "flag configuration from Flagsmith is unavailable", [P, R])
        else:
            if config.created_at is None:
                acc.miss(K.FLAG_AGE, "flag creation date unknown", [R])
            else:
                age = (now - config.created_at).days
                if age < p.min_age_days:
                    acc.add(K.FLAG_AGE, "flagsmith", f"flag is {age} days old (policy minimum {p.min_age_days})", D.OPPOSES, w.young, age)
                    hard_not_stale = True
                else:
                    acc.add(K.FLAG_AGE, "flagsmith", f"flag is {age} days old; age alone does not indicate staleness", D.SUPPORTS, w.age, age)

            tags = p.long_lived_tags_in(config.tags)
            if tags:
                acc.add(K.LONG_LIVED_TAG, "flagsmith", f"flag is tagged {sorted(tags)} (long-lived by design)", D.OPPOSES, w.long_lived_tag)
                hard_not_stale = True

            if not config.production:
                acc.miss(K.PRODUCTION_STATE, "no production environment state available", [P, R])
            else:
                uniform = config.uniform_production_state()
                split = [e for e in config.production if not e.is_uniform]
                if split:
                    detail = ", ".join(f"{e.environment}: {e.segment_overrides} segment / {e.identity_overrides} identity overrides"
                                       + (f", {e.percentage_allocation}% split" if e.percentage_allocation not in (None, 0, 100) else "")
                                       for e in split)
                    acc.add(K.PRODUCTION_TARGETING, "flagsmith", f"production targeting is active ({detail})", D.OPPOSES, w.production_targeting)
                    hard_not_stale = True
                elif uniform is None:
                    acc.add(K.PRODUCTION_TARGETING, "flagsmith", "production environments disagree on the flag state", D.OPPOSES,
                            w.production_environments_disagree)
                    hard_not_stale = True
                else:
                    acc.add(K.PRODUCTION_STATE, "flagsmith",
                            f"flag is uniformly {'enabled (100%)' if uniform else 'disabled'} in all production environments; "
                            "this alone does not prove the rollout is finished", D.SUPPORTS, w.uniform_production, uniform)
                    direction = CleanupDirection.keeping(uniform)
                    if config.non_production:
                        if config.environments_agree():
                            acc.add(K.ENVIRONMENTS_AGREE, "flagsmith", "all non-production environments match production", D.SUPPORTS,
                                    w.environments_agree)
                        else:
                            acc.add(K.ENVIRONMENTS_AGREE, "flagsmith",
                                    "non-production environments differ from production (may still be toggled for testing)", D.OPPOSES,
                                    w.environments_agree)

                last = config.last_production_change()
                if last is None:
                    acc.miss(K.CONFIG_STABILITY, "no production configuration change history available", [R])
                else:
                    days = (now - last).days
                    if days < p.stable_config_days:
                        acc.add(K.CONFIG_STABILITY, "flagsmith", f"production configuration changed {days} days ago", D.OPPOSES,
                                w.config_recently_changed, days, last)
                        acc.block(B.RECENT_CONFIG_CHANGE,
                                  f"production configuration changed {days} days ago (policy requires {p.stable_config_days} stable days)", P)
                    else:
                        acc.add(K.CONFIG_STABILITY, "flagsmith", f"production configuration unchanged for {days} days", D.SUPPORTS,
                                w.config_stable, days, last)

            if not config.owners:
                acc.miss(K.OWNERSHIP, "flag has no recorded owner who can confirm its purpose", [R])
            else:
                acc.add(K.OWNERSHIP, "flagsmith", f"owners: {', '.join(config.owners)}", D.NEUTRAL, value=len(config.owners))

            oc = config.owner_confirmation
            if oc is None:
                acc.miss(K.OWNER_CONFIRMATION, "owner has not confirmed whether the flag is still needed", [R] if p.require_owner_confirmation else [])
            elif oc.purpose in p.long_lived_purposes:
                acc.add(K.OWNER_CONFIRMATION, "owner", f"{oc.confirmed_by} confirmed purpose '{oc.purpose.value}' (long-lived)", D.OPPOSES,
                        w.owner_long_lived_purpose)
                hard_not_stale = True
            elif oc.still_needed is True:
                acc.add(K.OWNER_CONFIRMATION, "owner", f"{oc.confirmed_by} confirmed the flag is still needed", D.OPPOSES, w.owner_still_needed)
                hard_not_stale = True
            elif oc.still_needed is False:
                acc.add(K.OWNER_CONFIRMATION, "owner", f"{oc.confirmed_by} confirmed the flag is no longer needed ({oc.purpose.value})",
                        D.SUPPORTS, w.owner_not_needed, observed_at=oc.confirmed_at)
            else:
                acc.miss(K.OWNER_CONFIRMATION, "owner confirmed the purpose but not whether it is still needed", [R])

            if config.is_archived:
                acc.add(K.ARCHIVED, "flagsmith", "flag is already archived in Flagsmith", D.NEUTRAL, value=True)

        # ---------------- code evidence ----------------
        cov = coverage or ConsumerCoverage(scanned_repositories=analysis.repositories if analysis else [])
        refs = analysis.references if analysis else []
        confirmed = [r for r in refs if r.classification == ReferenceClassification.CONFIRMED]
        potential = [r for r in refs if r.classification == ReferenceClassification.POTENTIAL]
        dynamic = []
        for r in (analysis.unresolved_dynamic_references if analysis else []):
            review = next((rv for rv in cov.dynamic_reference_reviews if rv.reference_id == r.id and rv.excludes(flag_name)), None)
            if review is None:
                dynamic.append(r)
            else:
                acc.add(K.DYNAMIC_REFERENCE_REVIEW, "owner",
                        f"{review.reviewed_by} reviewed dynamic reference {r.location.file_path}:{r.location.line} "
                        f"(`{r.argument_expression}`) and confirmed it does not evaluate this flag", D.NEUTRAL,
                        value=r.id, observed_at=review.reviewed_at)
        if analysis is None:
            acc.miss(K.CODE_SCAN, "no code analysis available", [P, R])
        else:
            locs = sorted({f"{r.repository}:{r.location.file_path}" for r in refs})
            if confirmed:
                acc.add(K.CODE_REFERENCE_COUNT, "code_scan",
                        f"{len(confirmed)} confirmed reference(s) in {len(locs)} file(s): {', '.join(locs)}", D.NEUTRAL, value=len(confirmed))
            else:
                acc.add(K.CODE_REFERENCE_COUNT, "code_scan",
                        f"no confirmed references in {', '.join(analysis.repositories)}; not proof of non-use", D.SUPPORTS, w.zero_references, 0)
            if potential:
                acc.block(B.POTENTIAL_REFERENCES, f"{len(potential)} unconfirmed reference(s) need review: "
                          + ", ".join(f"{r.location.file_path}:{r.location.line}" for r in potential), P)
            if dynamic:
                acc.block(B.DYNAMIC_REFERENCES, f"{len(dynamic)} dynamic reference(s) may evaluate this flag at runtime: "
                          + ", ".join(f"{r.repository}:{r.location.file_path}:{r.location.line}" for r in dynamic), P)
            if any(not b.determinable for b in analysis.branches):
                acc.uncertainty.append("some flag-controlled branches are compound/indeterminate; cleanup will need manual edits")
            value_only = refs and all(r.usage_type in (UsageType.VALUE_RETRIEVAL, UsageType.HOOK_SUBSCRIPTION) for r in refs)
            if value_only and config is not None and direction != CleanupDirection.UNDETERMINED:
                same, val = config.uniform_production_value()
                if same:
                    direction, inline_value = CleanupDirection.INLINE_VALUE, val
                else:
                    direction = CleanupDirection.UNDETERMINED
                    acc.uncertainty.append("flag is used for its value, but production values differ")
            if not refs:
                direction = CleanupDirection.ARCHIVE_ONLY if direction != CleanupDirection.UNDETERMINED else direction

        # Coverage: code we did not scan may still use the flag.
        if cov.known_external_consumers:
            acc.block(B.EXTERNAL_CONSUMERS, "known unscanned consumers: " + ", ".join(cov.known_external_consumers), P)
        if cov.all_consumers_scanned is not True:
            acc.miss(K.CONSUMER_COVERAGE, "not confirmed that every codebase consuming this flag was scanned",
                     [R] if not confirmed else [])

        # Activity / evaluation data
        act = config.activity if config else None
        if act is None or act.evaluation_count is None:
            acc.miss(K.EVALUATION_ACTIVITY, "no flag evaluation analytics available", [R] if not confirmed else [])
        else:
            recent = act.last_evaluated_at is not None and (now - act.last_evaluated_at) <= timedelta(days=p.activity_window_days)
            if not confirmed and (act.evaluation_count > 0 or recent):
                acc.add(K.EVALUATION_ACTIVITY, act.source,
                        f"{act.evaluation_count} evaluation(s) in the last {act.window_days} days but no references in scanned code: "
                        "an unscanned consumer is likely evaluating it", D.OPPOSES, w.evaluated_by_unscanned_consumer, act.evaluation_count)
                acc.block(B.UNSCANNED_CONSUMER_ACTIVITY, "flag is evaluated by code that was not scanned", P)
            else:
                acc.add(K.EVALUATION_ACTIVITY, act.source,
                        f"{act.evaluation_count} evaluation(s) in the last {act.window_days} days", D.NEUTRAL, value=act.evaluation_count)

        # Lifecycle
        state = lifecycle.state if lifecycle else None
        if state in ACTIVE_LIFECYCLE:
            acc.add(K.LIFECYCLE_STATE, "lifecycle", f"lifecycle state is '{state.value}' (not released)", D.OPPOSES, w.lifecycle_active, state.value)
        elif state is not None:
            acc.add(K.LIFECYCLE_STATE, "lifecycle", f"lifecycle state is '{state.value}'", D.SUPPORTS, w.lifecycle_released, state.value)
        if direction == CleanupDirection.UNDETERMINED and config is not None and not hard_not_stale:
            acc.block(B.UNDETERMINED_DIRECTION, "cannot determine which code path to keep", P)

        # ---------------- status ----------------
        score = acc.score
        if hard_not_stale:
            status = StaleStatus.NOT_STALE
        elif config is None or analysis is None or not config.production:
            status = StaleStatus.INSUFFICIENT_EVIDENCE
        elif score < p.potential_threshold:
            status = StaleStatus.NOT_STALE
        else:
            status = StaleStatus.POTENTIALLY_STALE
            ready_blocked = [m for m in acc.missing if R in m.blocks]
            if not ready_blocked:
                status = StaleStatus.READY_FOR_CLEANUP
                if self._cleanup_completed(lifecycle) and not refs and not dynamic:
                    status = StaleStatus.SAFE_TO_RETIRE
        cap = min((b.caps_status_at for b in acc.blockers), key=lambda s: s.rank, default=None)
        if cap is not None and status.rank > cap.rank:
            status = cap

        n_missing = len(acc.missing)
        if status == StaleStatus.INSUFFICIENT_EVIDENCE:
            confidence = INSUFFICIENT_CONFIDENCE
        else:
            confidence = max(0.05, min(0.95, (0.5 + min(abs(score), 1.0) / 2) * (1 - 0.08 * n_missing) * (1 - 0.1 * len(acc.blockers))))

        return StaleFlagFinding(
            id=stable_id("stale", flag_name, p.id, p.version, status.value, score, now.date().isoformat()),
            flag_id=config.flag_id if config else flag_name,
            flag_name=flag_name,
            status=status,
            confidence=round(confidence, 2),
            score=score,
            cleanup_direction=direction,
            inline_value=inline_value,
            lifecycle_state=state,
            evidence=acc.items,
            missing_evidence=acc.missing,
            blockers=acc.blockers,
            uncertainty=acc.uncertainty,
            recommended_next_action=_next_action(status, acc),
            policy_id=p.id,
            policy_version=p.version,
            evaluated_at=now,
        )

    @staticmethod
    def _cleanup_completed(lifecycle: FlagLifecycle | None) -> bool:
        if lifecycle is None or lifecycle.state != LifecycleState.CLEANUP_IN_PROGRESS:
            return False
        kinds = {e.kind for rec in lifecycle.history for e in rec.evidence if e.reference}
        return EvidenceKind.CLEANUP_VERIFIED in kinds and EvidenceKind.CLEANUP_MERGED in kinds


def _next_action(status: StaleStatus, acc: _Acc) -> str:
    if status == StaleStatus.NOT_STALE:
        return "No cleanup action. Re-evaluate later or when configuration changes."
    if status == StaleStatus.INSUFFICIENT_EVIDENCE:
        return "Collect missing evidence: " + "; ".join(m.description for m in acc.missing)
    if status == StaleStatus.POTENTIALLY_STALE:
        todo = [b.description for b in acc.blockers] + [m.description for m in acc.missing if StaleStatus.READY_FOR_CLEANUP in m.blocks]
        return "Ask the flag owner to review. Before cleanup: " + ("; ".join(todo) if todo else "confirm the flag is no longer needed")
    if status == StaleStatus.READY_FOR_CLEANUP:
        return "Generate a cleanup plan and patch for human review; do not archive the flag until cleanup is merged and verified."
    return "Cleanup is merged and verified. Archiving in Flagsmith still requires explicit owner and reviewer approval."
