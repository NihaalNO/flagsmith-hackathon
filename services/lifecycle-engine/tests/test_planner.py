from __future__ import annotations

import pytest

from lifecycle_engine.agents.llm import LLMUnavailableError, MockLLMProvider
from lifecycle_engine.agents.planner import CleanupPlanner
from lifecycle_engine.agents.validation import validate_narrative
from lifecycle_engine.analyzers.code_intelligence import CodeIntelligence
from lifecycle_engine.cleanup.patcher import PatchGenerator
from lifecycle_engine.discovery.scanner import CodebaseSnapshot
from lifecycle_engine.policies.stale_detector import StaleFlagDetector
from lifecycle_engine.schemas.flags import ConsumerCoverage, DynamicReferenceReview
from lifecycle_engine.schemas.lifecycle import ApprovalRole
from lifecycle_engine.schemas.planning import LLMPlanNarrative, LLMStatus, RecommendedAction, RiskLevel, StatementType
from lifecycle_engine.schemas.common import EvidenceDirection
from lifecycle_engine.schemas.planning import EvidenceRefKind
from lifecycle_engine.schemas.stale import EvidenceItem, StaleSignal, StaleStatus

from tests.builders import NOW, sample_configs


@pytest.fixture(scope="module")
def ctx():
    from tests.conftest import CHECKOUT, PRICING

    targets = [CHECKOUT, PRICING]
    cfg = sample_configs()["new_checkout"]
    analysis = CodeIntelligence(CodebaseSnapshot(targets)).analyze("new_checkout", cfg)
    review = DynamicReferenceReview(reference_id=analysis.unresolved_dynamic_references[0].id, reviewed_by="lead",
                                    reviewed_at=NOW, excluded_flags=["new_checkout"])
    stale = StaleFlagDetector().evaluate("new_checkout", config=cfg, analysis=analysis, now=NOW,
                                         coverage=ConsumerCoverage(all_consumers_scanned=True, dynamic_reference_reviews=[review]))
    patch = PatchGenerator(CodebaseSnapshot(targets)).generate("new_checkout", stale.cleanup_direction)
    return {"targets": targets, "analysis": analysis, "stale": stale, "patch": patch}


def test_deterministic_plan_without_llm(ctx):
    plan = CleanupPlanner().plan(analysis=ctx["analysis"], stale=ctx["stale"], patch=ctx["patch"])
    assert plan.stale_status == StaleStatus.READY_FOR_CLEANUP
    assert plan.recommended_action == RecommendedAction.PREPARE_CLEANUP_PATCH
    assert plan.llm.status == LLMStatus.NOT_CONFIGURED
    assert plan.is_recommendation is True
    assert plan.patch_id == ctx["patch"].id
    assert set(plan.affected_files) == {"acme/checkout-web:src/checkout/CheckoutPage.tsx", "acme/checkout-web:src/lib/cart.ts",
                                        "acme/pricing-service:src/handlers.ts"}
    assert any("LegacyCheckout" in p for p in plan.obsolete_code_paths)
    assert plan.required_approvals == [ApprovalRole.FLAG_OWNER, ApprovalRole.CODE_REVIEWER]
    assert {v.kind for v in plan.verification_requirements} == {"tests", "static_check", "rescan", "manual_review"}
    ids = {e.id for e in plan.evidence}
    for s in plan.statements:
        assert set(s.evidence_ids) <= ids
        if s.type == StatementType.FACT:
            assert s.evidence_ids
    assert any("2 repositories" in r.description for r in plan.risk.items)


def test_stale_signals_are_structured_evidence(ctx):
    plan = CleanupPlanner().plan(analysis=ctx["analysis"], stale=ctx["stale"], patch=ctx["patch"])
    signals = [e for e in plan.evidence if e.kind == EvidenceRefKind.STALE_SIGNAL]
    assert {e.signal for e in signals} == {e.kind for e in ctx["stale"].evidence}
    supporting = {e.id for e in signals if e.direction == EvidenceDirection.SUPPORTS}
    facts = {i for s in plan.statements if s.type == StatementType.FACT for i in s.evidence_ids}
    assert supporting and supporting <= facts


def test_archived_claim_is_allowed_only_when_evidence_shows_it(ctx):
    claim = {"reasoning_summary": "The flag is archived in Flagsmith.", "statements": []}
    stale = ctx["stale"]
    archived = stale.model_copy(update={"evidence": [*stale.evidence, EvidenceItem(
        id="ev_archived", kind=StaleSignal.ARCHIVED, source="flagsmith", description="flag is already archived in Flagsmith")]})
    assert CleanupPlanner(MockLLMProvider(response=claim)).plan(analysis=ctx["analysis"], stale=stale).llm.status \
        == LLMStatus.REJECTED_INVALID_OUTPUT
    assert CleanupPlanner(MockLLMProvider(response=claim)).plan(analysis=ctx["analysis"], stale=archived).llm.status == LLMStatus.USED


def test_mock_llm_output_is_used_when_valid(ctx):
    llm = MockLLMProvider()
    plan = CleanupPlanner(llm).plan(analysis=ctx["analysis"], stale=ctx["stale"], patch=ctx["patch"])
    assert plan.llm.status == LLMStatus.USED, plan.llm.validation_errors
    assert plan.reasoning_summary.startswith("Mock narrative")
    assert "Evidence packet" in llm.calls[0]["prompt"]
    # deterministic decisions are untouched by the LLM
    assert plan.recommended_action == RecommendedAction.PREPARE_CLEANUP_PATCH
    assert plan.proposed_changes == CleanupPlanner().plan(analysis=ctx["analysis"], stale=ctx["stale"], patch=ctx["patch"]).proposed_changes


@pytest.mark.parametrize("bad,needle", [
    ({"reasoning_summary": "Remove src/lib/payments.ts", "statements": []}, "src/lib/payments.ts"),
    ({"reasoning_summary": "See src/lib/cart.ts:999", "statements": []}, "cart.ts:999"),
    ({"reasoning_summary": "ok", "statements": [{"type": "fact", "text": "x", "evidence_ids": ["ref_invented"]}]}, "unknown evidence"),
    ({"reasoning_summary": "ok", "statements": [{"type": "fact", "text": "uncited", "evidence_ids": []}]}, "cites no evidence"),
    ({"reasoning_summary": "The flag is safe to delete.", "statements": []}, "claims safety"),
    ({"reasoning_summary": "All tests passed.", "statements": []}, "test results"),
    ({"reasoning_summary": "The flag has been archived.", "statements": []}, "lifecycle/repository state"),
    ({"reasoning_summary": "ok", "statements": [], "proposed_changes": [{"file": "x.ts"}]}, "schema"),
])
def test_llm_cannot_invent_paths_locations_or_claims(ctx, bad, needle):
    plan = CleanupPlanner(MockLLMProvider(response=bad)).plan(analysis=ctx["analysis"], stale=ctx["stale"], patch=ctx["patch"])
    assert plan.llm.status == LLMStatus.REJECTED_INVALID_OUTPUT
    assert any(needle in e for e in plan.llm.validation_errors), plan.llm.validation_errors
    # deterministic narrative used instead
    deterministic = CleanupPlanner().plan(analysis=ctx["analysis"], stale=ctx["stale"], patch=ctx["patch"])
    assert (plan.reasoning_summary, plan.statements) == (deterministic.reasoning_summary, deterministic.statements)


@pytest.mark.parametrize("text", [
    "It is not safe to delete until the cleanup is merged; tests have not been run.",
    "Archive the flag in Flagsmith only once the cleanup PR has been reviewed, verified and is merged.",
    "Retirement must wait until verification passes and the pull request is merged into main.",
])
def test_negated_or_conditional_claims_are_allowed(text):
    n, errors = validate_narrative({"reasoning_summary": text, "statements": []}, LLMPlanNarrative,
                                   evidence=[], locations={}, stale_status=StaleStatus.READY_FOR_CLEANUP)
    assert errors == [] and n is not None


@pytest.mark.parametrize("text,needle", [
    ("Not ready yet. The flag has been archived.", "lifecycle/repository state"),
    ("Do not wait. Tests passed in CI.", "test results"),
    ("Review done; it is safe to delete.", "claims safety"),
])
def test_negation_in_another_sentence_does_not_excuse_a_claim(text, needle):
    n, errors = validate_narrative({"reasoning_summary": text, "statements": []}, LLMPlanNarrative,
                                   evidence=[], locations={}, stale_status=StaleStatus.READY_FOR_CLEANUP)
    assert n is None and any(needle in e for e in errors), errors
    assert any('"' in e for e in errors)  # offending sentence is quoted for review


def test_known_file_and_line_are_allowed(ctx):
    ref = next(r for r in ctx["analysis"].references if r.location.file_path == "src/lib/cart.ts")
    plan = CleanupPlanner(MockLLMProvider(response={
        "reasoning_summary": f"The check at src/lib/cart.ts:{ref.location.line} gates the legacy total.",
        "statements": [{"type": "fact", "text": "cart.ts references the flag", "evidence_ids": [ref.id]}],
    })).plan(analysis=ctx["analysis"], stale=ctx["stale"], patch=ctx["patch"])
    assert plan.llm.status == LLMStatus.USED, plan.llm.validation_errors


class _Exploding:
    name, model = "boom", "x"

    def complete_json(self, **_):
        raise LLMUnavailableError("network down")


def test_unavailable_llm_does_not_break_planning_or_analysis(ctx):
    plan = CleanupPlanner(_Exploding()).plan(analysis=ctx["analysis"], stale=ctx["stale"], patch=ctx["patch"])
    assert plan.llm.status == LLMStatus.UNAVAILABLE and plan.llm.error == "network down"
    assert plan.recommended_action == RecommendedAction.PREPARE_CLEANUP_PATCH and plan.statements


def test_not_ready_flag_gets_no_patch_and_owner_review(sample_targets):
    cfg = sample_configs()["legacy_search"]
    a = CodeIntelligence(CodebaseSnapshot(sample_targets)).analyze("legacy_search", cfg)
    stale = StaleFlagDetector().evaluate("legacy_search", config=cfg, analysis=a, now=NOW)
    plan = CleanupPlanner().plan(analysis=a, stale=stale)
    assert plan.recommended_action == RecommendedAction.REQUEST_OWNER_REVIEW
    assert plan.patch_id is None and plan.proposed_changes == []
    assert plan.risk.overall == RiskLevel.HIGH  # dynamic reference blocker
