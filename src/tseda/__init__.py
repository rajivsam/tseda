"""tseda package."""

from importlib.resources import files

from tseda.notebook_api import (
	EXAMPLE_DATASETS,
	AVAILABLE_BIN_ALGORITHMS,
	AVAILABLE_ANALYSIS_MODES,
	NotebookThreeStepAPI,
	SuitabilityResult,
	list_example_datasets,
	load_example_series,
	load_series_from_csv,
)
from tseda.segmentation.pelt_segmentation import (
    DEFAULT_MIN_SEGMENT_POINTS,
    build_adjusted_analysis_segment,
    get_short_segment_confirmation_message,
    infer_cadence_from_series,
    resolve_minimum_segment_points,
    select_pelt_model,
)
from tseda.decomposition.process_diagnostics import (
	PeriodicComponent,
	PersistentComponent,
	ProcessAnalysisResult,
	ProcessClassification,
	DecompositionSuitability,
)
from tseda.evidence_capture import (
	EVIDENCE_SCHEMA_VERSION,
	EvidenceRecordValidationError,
	build_evidence_record,
	build_failure_evidence_record,
	serialize_evidence_record,
	validate_evidence_record,
)


def get_agent_instructions() -> str:
    """Return the packaged AGENTS.md content.

    This helper makes the agent documentation available to installed
    consumers of the package.
    """
    agent_file = files(__package__).joinpath("AGENTS.md")
    return agent_file.read_text(encoding="utf-8")

__all__ = [
	"__version__",
	"AVAILABLE_BIN_ALGORITHMS",
	"AVAILABLE_ANALYSIS_MODES",
	"EXAMPLE_DATASETS",
	"EVIDENCE_SCHEMA_VERSION",
	"DEFAULT_MIN_SEGMENT_POINTS",
	"EvidenceRecordValidationError",
	"NotebookThreeStepAPI",
	"DecompositionSuitability",
	"PeriodicComponent",
	"PersistentComponent",
	"ProcessAnalysisResult",
	"ProcessClassification",
	"SuitabilityResult",
	"build_evidence_record",
	"build_failure_evidence_record",
	"build_adjusted_analysis_segment",
	"get_short_segment_confirmation_message",
	"infer_cadence_from_series",
	"resolve_minimum_segment_points",
	"select_pelt_model",
	"list_example_datasets",
	"load_example_series",
	"load_series_from_csv",
	"get_agent_instructions",
	"serialize_evidence_record",
	"validate_evidence_record",
]
__version__ = "3.9.0"
