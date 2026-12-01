"""FlagPilot lifecycle intelligence engine.

Deterministic analysis (discovery, code intelligence, lifecycle, stale detection,
verification) never depends on an LLM. The cleanup planner can use an injectable
LLM provider for narrative reasoning, but every fact it emits is validated against
deterministic evidence.

Consumers import from this module; the subpackages are the engine's internals.
"""

from .version import ENGINE_VERSION

from .agents.llm import PROVIDER_KINDS, LLMProvider, LLMUnavailableError, provider_from_config
from .analyzers.code_intelligence import CodeIntelligence
from .discovery.scanner import CodebaseSnapshot
from .discovery.sources import tarball_checkout
from .experiments.stats import analyze_experiment
from .pipeline import FlagCase
from .schemas.discovery import ReferenceClassification
from .schemas.experiments import ExperimentAnalysis, ExperimentDesign, VariantInput
from .schemas.flags import EnvironmentFlagState, FeatureType, FlagConfiguration
from .schemas.lifecycle import FlagLifecycle, LifecycleState
from .schemas.stale import StaleStatus
from .schemas.verdict import Activity, ExperimentStatusInput, FlagVerdict, Usefulness
from .state_machine.machine import TRANSITION_RULES

__all__ = [
    "ENGINE_VERSION", "PROVIDER_KINDS", "LLMProvider", "LLMUnavailableError", "provider_from_config",
    "CodeIntelligence", "CodebaseSnapshot", "tarball_checkout", "analyze_experiment", "FlagCase",
    "ExperimentDesign", "VariantInput", "EnvironmentFlagState", "FeatureType", "FlagConfiguration",
    "FlagLifecycle", "LifecycleState", "ExperimentStatusInput", "TRANSITION_RULES", "ReferenceClassification",
    "ExperimentAnalysis", "Activity", "FlagVerdict", "Usefulness", "StaleStatus",
]
