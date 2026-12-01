"""Validate LLM output against deterministic evidence. Any violation rejects the output."""

from __future__ import annotations

import re
from typing import TypeVar

from pydantic import ValidationError

from ..discovery.languages import SOURCE_EXTENSIONS
from ..schemas.planning import EvidenceRef, LLMNarrative, StatementType
from ..schemas.stale import StaleSignal, StaleStatus

N = TypeVar("N", bound=LLMNarrative)

# File-like mentions: the engine's source extensions plus common config/other-language files.
_EXTENSIONS = "|".join(sorted((e.removeprefix(".") for e in SOURCE_EXTENSIONS), key=lambda e: (-len(e), e)) + ["py", "json", "ya?ml"])
FILE_RE = re.compile(rf"(?<![\w@])((?:[\w.-]+/)*[\w.-]+\.(?:{_EXTENSIONS}))(?::(\d+))?")
SAFETY_CLAIM_RE = re.compile(r"\b(safe(?:ly)?|guaranteed|certain(?:ly)?)\s+(?:to\s+)?(delete|remove|retire|archive)\b", re.I)
TEST_CLAIM_RE = re.compile(r"\btests?\s+(?:have\s+|has\s+|all\s+)?(pass(?:ed|es)?|succeed(?:ed|s)?|green)\b", re.I)
STATE_CLAIM_RE = re.compile(r"\b(?:flag\s+)?(?:is|was|has been|is now)\s+(retired|archived|merged)\b", re.I)
NEGATORS_RE = re.compile(r"\b(not|never|no|until|before|once|after|if|when|unless|whether|cannot|can't|isn't|only|must|should|wait|pending)\b", re.I)
CLAUSE_BREAK_RE = re.compile(r"[.;:!?\n]")


def _affirmative(pattern: re.Pattern, text: str) -> re.Match | None:
    """First match that is not negated, conditional or prescriptive within its sentence
    ('not safe to delete', 'archive only once the PR has been reviewed and is merged')."""
    for m in pattern.finditer(text):
        before = text[: m.start()]
        breaks = list(CLAUSE_BREAK_RE.finditer(before))
        clause = before[breaks[-1].end():] if breaks else before
        if not NEGATORS_RE.search(clause):
            return m
    return None


def _texts(n: LLMNarrative) -> list[str]:
    risks = getattr(n, "risks", [])
    out = [n.reasoning_summary, *(s.text for s in n.statements), *(r.description for r in risks),
           *(r.mitigation or "" for r in risks)]
    if getattr(n, "patch_rationale", None):
        out.append(n.patch_rationale)
    return out


def validate_narrative(raw: dict, model: type[N], *, evidence: list[EvidenceRef], locations: dict[str, set[int]],
                       stale_status: StaleStatus) -> tuple[N | None, list[str]]:
    """Parse `raw` as `model` and check it against the evidence packet; any violation rejects it."""
    try:
        n = model.model_validate(raw)
    except ValidationError as exc:
        return None, [f"schema: {e['loc']}: {e['msg']}" for e in exc.errors()]
    evidence_ids = {e.id for e in evidence}
    # Saying the flag is archived is a fact only when the evidence shows it.
    archived = any(e.signal == StaleSignal.ARCHIVED for e in evidence)
    errors: list[str] = []
    for i, s in enumerate(n.statements):
        unknown = [e for e in s.evidence_ids if e not in evidence_ids]
        if unknown:
            errors.append(f"statement {i} cites unknown evidence ids {unknown}")
        if s.type == StatementType.FACT and not s.evidence_ids:
            errors.append(f"statement {i} is labelled a fact but cites no evidence")
    for i, r in enumerate(getattr(n, "risks", [])):
        unknown = [e for e in r.evidence_ids if e not in evidence_ids]
        if unknown:
            errors.append(f"risk {i} cites unknown evidence ids {unknown}")
    known_files = set(locations)
    for text in _texts(n):
        for m in FILE_RE.finditer(text):
            path, line = m.group(1), m.group(2)
            match = next((f for f in known_files if f == path or f.endswith("/" + path)), None)
            if match is None:
                errors.append(f"mentions file '{path}' that is not in the analysis evidence")
            elif line is not None and locations[match] and int(line) not in locations[match]:
                errors.append(f"mentions {path}:{line}, which is not a known reference/edit location")
        safety = _affirmative(SAFETY_CLAIM_RE, text)
        if safety and stale_status != StaleStatus.SAFE_TO_RETIRE:
            errors.append(f"claims safety ('{safety.group(0)}') not established by the stale assessment: {_around(text, safety)}")
        tm = _affirmative(TEST_CLAIM_RE, text)
        if tm:
            errors.append(f"claims test results; no tests have been run at planning time: {_around(text, tm)}")
        sm = _affirmative(STATE_CLAIM_RE, text)
        if sm and not archived:
            errors.append(f"claims lifecycle/repository state ('{sm.group(0)}') not present in evidence: {_around(text, sm)}")
    return (None, errors) if errors else (n, [])


def _around(text: str, m: re.Match, width: int = 60) -> str:
    """The offending phrase with some context, so a rejection can be reviewed."""
    start, end = max(0, m.start() - width), min(len(text), m.end() + width)
    return f"\"{'…' if start else ''}{text[start:end]}{'…' if end < len(text) else ''}\""
