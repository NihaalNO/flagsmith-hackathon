"""Build the evidence packet: the *only* facts the planner (and any LLM) may cite."""

from __future__ import annotations

from ..schemas.analysis import FlagAnalysisReport
from ..schemas.common import stable_id
from ..schemas.patch import CleanupPatch
from ..schemas.planning import EvidenceRef, EvidenceRefKind as K
from ..schemas.stale import StaleFlagFinding


def build_evidence(analysis: FlagAnalysisReport | None, stale: StaleFlagFinding,
                   patch: CleanupPatch | None) -> list[EvidenceRef]:
    out: list[EvidenceRef] = []
    if analysis is not None:
        for r in analysis.references:
            out.append(EvidenceRef(id=r.id, kind=K.CODE_REFERENCE, location=r.location,
                                   summary=f"{r.classification.value} {r.api.value} ({r.usage_type.value}) at "
                                           f"{r.repository}:{r.location.file_path}:{r.location.line}"))
        for r in analysis.unresolved_dynamic_references:
            out.append(EvidenceRef(id=r.id, kind=K.DYNAMIC_REFERENCE, location=r.location,
                                   summary=f"dynamic flag name `{r.argument_expression}` at {r.repository}:{r.location.file_path}:{r.location.line}"))
        for b in analysis.branches:
            out.append(EvidenceRef(id=b.id, kind=K.BRANCH, location=b.construct_span,
                                   summary=f"{b.kind.value} on `{b.condition}` ({'determinable' if b.determinable else 'indeterminate'})"))
        for s in analysis.related_symbols:
            if s.defined_at is None:
                continue
            out.append(EvidenceRef(id=stable_id("sym", analysis.id, s.name, s.relation.value, length=12), kind=K.RELATED_SYMBOL,
                                   location=s.defined_at,
                                   summary=f"{s.kind} `{s.name}` ({s.relation.value}"
                                           + (", only used behind the flag)" if s.exclusively_flag_gated else ")")))
        for t in analysis.related_tests:
            out.append(EvidenceRef(id=stable_id("test", t.repository, t.file_path, length=12), kind=K.RELATED_TEST,
                                   summary=f"{t.strength} test association {t.repository}:{t.file_path}: {'; '.join(t.reasons)}"))
        for f in analysis.findings:
            out.append(EvidenceRef(id=f.id, kind=K.ANALYSIS_FINDING, location=f.location, summary=f.message,
                                   is_hypothesis=f.is_hypothesis))
    for e in stale.evidence:
        out.append(EvidenceRef(id=e.id, kind=K.STALE_SIGNAL, signal=e.kind, direction=e.direction, summary=e.description))
    for b in stale.blockers:
        out.append(EvidenceRef(id=stable_id("blk", stale.id, b.kind.value, length=12), kind=K.BLOCKER, summary=b.description))
    for m in stale.missing_evidence:
        out.append(EvidenceRef(id=stable_id("miss", stale.id, m.kind.value, length=12), kind=K.MISSING_EVIDENCE, summary=m.description))
    if patch is not None:
        for fc in patch.files:
            for e in fc.edits:
                out.append(EvidenceRef(id=stable_id("edit", patch.id, fc.repository, fc.file_path, e.line, e.description, length=12),
                                       kind=K.PATCH_EDIT, summary=f"{fc.repository}:{fc.file_path}:{e.line} {e.kind.value}: {e.description}"))
        for ms in patch.manual_steps:
            out.append(EvidenceRef(id=stable_id("manual", patch.id, ms.file_path, ms.line, ms.reason, length=12), kind=K.MANUAL_STEP,
                                   summary=f"{ms.repository}:{ms.file_path}:{ms.line} manual: {ms.reason}"))
    return out


def allowed_locations(evidence: list[EvidenceRef], patch: CleanupPatch | None,
                      analysis: FlagAnalysisReport | None) -> dict[str, set[int]]:
    """file path -> known line numbers (any line of a known span counts; empty set = file known, no lines)."""
    loc: dict[str, set[int]] = {}
    for t in (analysis.related_tests if analysis else []):
        loc.setdefault(t.file_path, set())
    for e in evidence:
        if e.location is not None:
            loc.setdefault(e.location.file_path, set()).update(range(e.location.line, e.location.end_line + 1))
    if patch is not None:
        for fc in patch.files:
            loc.setdefault(fc.file_path, set()).update(e.line for e in fc.edits)
        for ms in patch.manual_steps:
            loc.setdefault(ms.file_path, set()).add(ms.line)
    return loc
