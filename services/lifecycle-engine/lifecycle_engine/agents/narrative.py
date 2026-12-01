"""Ask an LLM for a narrative over an evidence packet, validate it, report how it went.

Shared by the cleanup planner and the flag verdict: the call, the validation against the
evidence and the resulting `LLMUsage` are the same for both; only the prompt, the context
and the narrative model differ.
"""

from __future__ import annotations

import json
from typing import TypeVar

from ..schemas.planning import EvidenceRef, LLMNarrative, LLMStatus, LLMUsage
from ..schemas.stale import StaleStatus
from .llm import LLMProvider, LLMUnavailableError
from .validation import validate_narrative

N = TypeVar("N", bound=LLMNarrative)

NOT_CONFIGURED = LLMUsage(status=LLMStatus.NOT_CONFIGURED)


def narrate(llm: LLMProvider, model: type[N], *, system: str, context: dict, evidence: list[EvidenceRef],
            locations: dict[str, set[int]], stale_status: StaleStatus) -> tuple[N | None, LLMUsage]:
    """(validated narrative, usage). The narrative is None when the LLM is unavailable or its
    output was rejected; `usage` says which, with the error or the validation problems."""
    usage = LLMUsage(status=LLMStatus.UNAVAILABLE, provider=llm.name, model=getattr(llm, "model", None))
    try:
        raw = llm.complete_json(system=system, prompt="Evidence packet:\n" + json.dumps(context, indent=1),
                                schema=model.model_json_schema(), context=context)
    except LLMUnavailableError as exc:
        return None, usage.model_copy(update={"error": str(exc)})
    parsed, errors = validate_narrative(raw, model, evidence=evidence, locations=locations, stale_status=stale_status)
    if parsed is None:
        return None, usage.model_copy(update={"status": LLMStatus.REJECTED_INVALID_OUTPUT, "validation_errors": errors})
    return parsed, usage.model_copy(update={"status": LLMStatus.USED})
