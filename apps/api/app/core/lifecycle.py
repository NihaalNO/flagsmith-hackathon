"""Lifecycle states and the moves a person may make on the board.

The states and their order come from the lifecycle engine. On the board a person may make
every move the engine's state machine defines (forward and rollback), and may also retire
a flag that never reached production (abandoned work), which the engine's evidence-gated
machine has no rule for.
"""

from enum import StrEnum

from lifecycle_engine import TRANSITION_RULES, LifecycleState

LifecycleStatus = StrEnum("LifecycleStatus", {s.name: s.value for s in LifecycleState})

S = LifecycleStatus
ABANDONABLE = {S.CREATED, S.IN_DEVELOPMENT, S.TESTING}

ALLOWED_TRANSITIONS: dict[LifecycleStatus, set[LifecycleStatus]] = {s: set() for s in LifecycleStatus}
for _rule in TRANSITION_RULES:
    ALLOWED_TRANSITIONS[S(_rule.from_state.value)].add(S(_rule.to_state.value))
for _state in ABANDONABLE:
    ALLOWED_TRANSITIONS[_state].add(S.RETIRED)


def can_transition(current: str, target: str) -> bool:
    return LifecycleStatus(target) in ALLOWED_TRANSITIONS[LifecycleStatus(current)]


def rank(status: str) -> int:
    """Position in the lifecycle (the engine's order)."""
    return LifecycleState(status).rank


def is_forward(current: str, target: str) -> bool:
    """A move later in the lifecycle (false: a step back)."""
    return rank(target) > rank(current)
