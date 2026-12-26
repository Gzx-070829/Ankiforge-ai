"""Pure application state and use cases for the AnkiForge AI workbench."""

from .models import (
    GenerationState,
    MaterialState,
    ReviewDecisionRecord,
    ReviewState,
    WorkbenchArtifactStatus,
    WorkbenchSessionState,
    WriteState,
    initial_workbench_state,
)
from .transitions import (
    change_mapping,
    change_target,
    close_session,
    complete_generation,
    fail_generation,
    mark_duplicate_check_current,
    record_review_decision,
    start_generation,
    update_material,
    write_is_ready,
)
from .legacy_bridge import project_legacy_session
from .store import WorkbenchSessionStore
from .review_use_cases import (
    MAX_REVIEW_CARD_TEXT_CHARS,
    ReviewSessionPort,
    ReviewUseCases,
)
from .write_coordinator import PreparedWrite, WorkbenchWriteCoordinator
from .preferences import PREFERENCES_SCHEMA_VERSION, WorkbenchPreferences


__all__ = [
    "GenerationState",
    "GenerationLifecycleResult",
    "IntelligentGenerationProgress",
    "MAX_REVIEW_CARD_TEXT_CHARS",
    "PreparedWrite",
    "PREFERENCES_SCHEMA_VERSION",
    "MaterialState",
    "ReviewDecisionRecord",
    "ReviewSessionPort",
    "ReviewState",
    "ReviewUseCases",
    "WorkbenchArtifactStatus",
    "WorkbenchSessionState",
    "WorkbenchSessionStore",
    "WorkbenchWriteCoordinator",
    "WorkbenchPreferences",
    "WriteState",
    "apply_coverage_supplement",
    "change_mapping",
    "change_target",
    "close_session",
    "complete_generation",
    "fail_generation",
    "execute_failed_retry_lifecycle",
    "execute_generation_lifecycle",
    "failed_generation_retry_is_available",
    "initial_workbench_state",
    "mark_duplicate_check_current",
    "project_legacy_session",
    "record_review_decision",
    "start_generation",
    "update_material",
    "write_is_ready",
]


# Opening the course workspace needs preferences, not the document analyzer.
# Preserve the existing package-level API for users of the classic workflow.
_GENERATION_EXPORTS = frozenset({
    "GenerationLifecycleResult", "IntelligentGenerationProgress",
    "apply_coverage_supplement", "execute_failed_retry_lifecycle",
    "execute_generation_lifecycle", "failed_generation_retry_is_available",
})


def __getattr__(name):
    if name in _GENERATION_EXPORTS:
        from . import generation_lifecycle
        return getattr(generation_lifecycle, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | _GENERATION_EXPORTS)
