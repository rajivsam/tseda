"""Build and persist reproducible KMDS evidence records for tseda analyses."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from importlib.metadata import PackageNotFoundError, version as package_version
import json
from pathlib import Path
import platform
import re
import subprocess
from typing import Any, Mapping, Sequence
from urllib.parse import urlsplit, urlunsplit
import uuid

import numpy as np
import pandas as pd

from tseda.config.config_loader import ConfigurationManager
from tseda.segmentation.pelt_segmentation import (
    build_adjusted_analysis_segment,
    infer_cadence_from_series,
    resolve_minimum_segment_points,
)


EVIDENCE_SCHEMA_VERSION = "1.0"
EVIDENCE_SCHEMA_MAJOR = 1
REQUIRED_RECORD_FIELDS = (
    "schema_version",
    "run_id",
    "analysis_timestamp_utc",
    "software",
    "input",
    "validation",
    "configuration",
    "segmentation",
    "process_assessment",
    "decision",
    "decomposition",
    "analyst_context",
    "recommendation",
    "errors",
)


class EvidenceRecordValidationError(ValueError):
    """Raised when an evidence record does not conform to the declared schema."""

    def __init__(self, errors: Sequence[str]):
        self.errors = list(errors)
        super().__init__("Invalid evidence record: " + "; ".join(self.errors))


def _json_safe(value: Any) -> Any:
    """Convert numpy/pandas values into deterministic JSON-compatible values."""
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if isinstance(value, pd.Timedelta):
        return value.isoformat()
    if isinstance(value, np.generic):
        return _json_safe(value.item())
    if isinstance(value, float) and not np.isfinite(value):
        return None
    if isinstance(value, Path):
        return value.name
    return value


def serialize_evidence_record(record: Mapping[str, Any]) -> str:
    """Serialize a canonical record without relying on lossy string coercion."""
    return json.dumps(_json_safe(record), sort_keys=True, separators=(",", ":"), allow_nan=False)


def validate_evidence_record(record: Mapping[str, Any]) -> list[str]:
    """Return schema validation errors for *record*.

    Unsupported major versions are rejected. Optional fields may be absent, but
    all canonical top-level objects must be present with the expected shape.
    """
    errors: list[str] = []
    if not isinstance(record, Mapping):
        return ["record must be an object"]

    for field in REQUIRED_RECORD_FIELDS:
        if field not in record:
            errors.append(f"missing required field: {field}")

    schema_version = str(record.get("schema_version", ""))
    try:
        major = int(schema_version.split(".", 1)[0])
    except (TypeError, ValueError):
        errors.append("schema_version must be a major.minor version")
        major = -1
    if major != EVIDENCE_SCHEMA_MAJOR:
        errors.append(f"unsupported schema major version: {schema_version or 'missing'}")

    for field in (
        "software",
        "input",
        "validation",
        "configuration",
        "segmentation",
        "process_assessment",
        "decision",
        "decomposition",
        "analyst_context",
        "recommendation",
    ):
        if field in record and not isinstance(record[field], Mapping):
            errors.append(f"{field} must be an object")

    if not str(record.get("run_id", "")).strip():
        errors.append("run_id must be non-empty")
    if not str(record.get("analysis_timestamp_utc", "")).strip():
        errors.append("analysis_timestamp_utc must be non-empty")
    if not isinstance(record.get("errors"), list):
        errors.append("errors must be an array")

    decision = record.get("decision")
    if isinstance(decision, Mapping):
        if decision.get("state") not in {"proceed", "stop", "qualify", "failure"}:
            errors.append("decision.state is invalid")
        reason_codes = decision.get("reason_codes")
        if not isinstance(reason_codes, list) or not reason_codes:
            errors.append("decision.reason_codes must contain at least one code")
        if not str(decision.get("reason", "")).strip():
            errors.append("decision.reason must be non-empty")

    validation = record.get("validation")
    if isinstance(validation, Mapping):
        if validation.get("status") not in {"valid", "invalid", "warning"}:
            errors.append("validation.status is invalid")
        if not isinstance(validation.get("checks"), list):
            errors.append("validation.checks must be an array")

    try:
        serialize_evidence_record(record)
    except (TypeError, ValueError) as exc:
        errors.append(f"record is not JSON serializable: {exc}")

    return errors


def assert_valid_evidence_record(record: Mapping[str, Any]) -> None:
    """Raise :class:`EvidenceRecordValidationError` for an invalid record."""
    errors = validate_evidence_record(record)
    if errors:
        raise EvidenceRecordValidationError(errors)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_pelt_regime_boundaries(
    series: pd.Series,
    model: str = "l2",
) -> list[tuple[int, int]]:
    """Return raw PELT regime ranges shared by UI and notebook capture."""
    from tseda.change_point.change_point_estimator import PELT_ChangePointEstimator

    estimator = PELT_ChangePointEstimator(series, model=model)
    labels = estimator.predict_series()
    breaks = [
        index
        for index in range(1, len(labels))
        if labels.iloc[index] != labels.iloc[index - 1]
    ]
    boundaries: list[tuple[int, int]] = []
    start = 0
    for end in [*breaks, len(series)]:
        if end > start:
            boundaries.append((start, int(end)))
            start = int(end)
    return boundaries or [(0, len(series))]


def _source_commit() -> tuple[str | None, str | None]:
    """Return the source commit and an explicit gap reason when unavailable."""
    package_root = Path(__file__).resolve().parents[2]
    try:
        result = subprocess.run(
            ["git", "-C", str(package_root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return None, "Source commit unavailable outside a source checkout."
    commit = result.stdout.strip()
    return (commit, None) if commit else (None, "Git returned an empty commit identifier.")


def _software_provenance(
    entry_point: str,
    configuration: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    try:
        installed_version = package_version("tseda")
    except PackageNotFoundError:
        installed_version = None
        errors.append(
            _error_item(
                "provenance",
                "package_version_unavailable",
                "The installed tseda package version could not be resolved.",
                "warning",
                True,
                "Build or install tseda with package metadata before publishing the record.",
            )
        )
    commit, commit_reason = _source_commit()
    if commit is None:
        errors.append(
            _error_item(
                "provenance",
                "source_commit_unavailable",
                commit_reason or "The source commit could not be resolved.",
                "warning",
                True,
                "Record the release tag or source commit alongside the exported record.",
            )
        )
    effective_configuration = _json_safe(
        dict(configuration or ConfigurationManager.load_config())
    )
    config_bytes = serialize_evidence_record(effective_configuration).encode("utf-8")
    config_checksum = hashlib.sha256(config_bytes).hexdigest()
    return {
        "package": "tseda",
        "version": installed_version,
        "release_identifier": installed_version,
        "source_commit": commit,
        "source_commit_reason": commit_reason,
        "python_version": platform.python_version(),
        "entry_point": entry_point,
        "configuration_identifier": f"sha256:{config_checksum}",
    }, errors


def _error_item(
    stage: str,
    code: str,
    message: str,
    severity: str,
    continued: bool,
    recommended_action: str,
) -> dict[str, Any]:
    return {
        "stage": stage,
        "code": code,
        "message": _redact_sensitive_text(message),
        "severity": severity,
        "continued": continued,
        "recommended_action": recommended_action,
    }


def _series_checksum(series: pd.Series) -> str:
    index_values = [
        pd.Timestamp(value).isoformat() if isinstance(value, pd.Timestamp) else str(value)
        for value in series.index
    ]
    values = np.asarray(pd.to_numeric(series, errors="coerce"), dtype=float)
    payload = {
        "index": index_values,
        "values": values.tolist(),
        "name": None if series.name is None else str(series.name),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=True).encode("utf-8")
    ).hexdigest()
    return f"sha256:{digest}"


def _redact_sensitive_text(value: Any) -> str | None:
    """Remove credentials and local directory paths from persisted text."""
    if value is None:
        return None
    text = str(value)
    text = re.sub(
        r"(?i)\b(token|secret|password|credential|api[_-]?key)=([^&\s;]+)",
        r"\1=<redacted>",
        text,
    )
    text = re.sub(r"(?<!:)/[^\s:;,]+", "<local-path>", text)
    text = re.sub(r"\b[A-Za-z]:\\[^\s:;,]+", "<local-path>", text)
    try:
        parsed = urlsplit(text)
    except ValueError:
        parsed = None
    if parsed and parsed.scheme and parsed.netloc:
        hostname = parsed.hostname or "<redacted-host>"
        port = f":{parsed.port}" if parsed.port else ""
        text = urlunsplit((parsed.scheme, f"{hostname}{port}", parsed.path, "", ""))
    return text


def _sanitize_file_name(value: str | None) -> str | None:
    if not value:
        return None
    without_query = str(value).split("?", 1)[0].split("#", 1)[0]
    return Path(without_query).name or None


def _sanitize_data_source(value: str | None) -> str | None:
    if not value:
        return "in_memory"
    stripped = str(value)
    if stripped.startswith(("http://", "https://")):
        parsed = urlsplit(stripped)
        return urlunsplit(
            (parsed.scheme, parsed.hostname or "<redacted-host>", parsed.path, "", "")
        )
    if "/" in stripped or "\\" in stripped:
        return _sanitize_file_name(stripped.replace("\\", "/")) or "local_file"
    return _redact_sensitive_text(stripped)


def _sanitize_input_metadata(metadata: Mapping[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for key, value in metadata.items():
        key_text = str(key)
        if key_text == "input_file_name":
            sanitized[key_text] = _sanitize_file_name(
                None if value is None else str(value)
            )
        elif key_text == "data_source":
            sanitized[key_text] = _sanitize_data_source(
                None if value is None else str(value)
            )
        elif isinstance(value, str):
            sanitized[key_text] = _redact_sensitive_text(value)
        else:
            sanitized[key_text] = _json_safe(value)
    return sanitized


def inspect_series_input(
    series: pd.Series,
    *,
    dataset_name: str | None = None,
    data_source: str | None = None,
    input_file_name: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Describe an input without persisting paths, credentials, or raw values."""
    values = pd.to_numeric(series, errors="coerce")
    index = pd.to_datetime(series.index, errors="coerce")
    timestamps_present = isinstance(series.index, pd.DatetimeIndex)
    parsed_index = pd.DatetimeIndex(index)
    valid_index = parsed_index.notna()
    sorted_index = parsed_index[valid_index].sort_values()
    missing_value_count = int(values.isna().sum())
    invalid_timestamp_count = int((~valid_index).sum())
    non_finite_count = int((~np.isfinite(values.to_numpy(dtype=float, na_value=np.nan))).sum())
    duplicate_count = int(parsed_index.duplicated().sum())
    deltas = pd.Series(sorted_index).diff().dropna()
    regular = bool(
        timestamps_present
        and len(sorted_index) > 1
        and not deltas.empty
        and deltas.nunique() == 1
    )
    interval = float(deltas.median().total_seconds()) if not deltas.empty else None
    cadence = infer_cadence_from_series(pd.Series(values.to_numpy(), index=index)) if len(index) else "unknown"

    errors: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []

    def add_check(
        name: str,
        passed: bool,
        code: str,
        action: str,
        count: int | None = None,
    ) -> None:
        check = {
            "name": name,
            "result": "pass" if passed else "fail",
            "failure_code": None if passed else code,
            "corrective_action": None if passed else action,
            "continued": True,
            "count": count,
        }
        checks.append(check)
        if not passed:
            errors.append(
                _error_item(
                    "validation",
                    code,
                    f"Input check failed: {name}.",
                    "warning",
                    True,
                    action,
                )
            )

    add_check("timestamp_parse", invalid_timestamp_count == 0, "invalid_timestamps", "Provide parseable timestamps for every row.", invalid_timestamp_count)
    add_check("numeric_values", missing_value_count == 0, "missing_or_nonnumeric_values", "Correct or remove rows with missing or non-numeric values.", missing_value_count)
    add_check("finite_values", non_finite_count == 0, "non_finite_values", "Replace or remove non-finite observations.", non_finite_count)
    add_check("unique_timestamps", duplicate_count == 0, "duplicate_timestamps", "Aggregate or remove duplicate timestamps.", duplicate_count)
    add_check("regular_cadence", regular, "irregular_timestamps", "Resample only when methodologically justified; otherwise record the irregular cadence.", None)
    has_timestamps = valid_index.any()
    add_check("timestamps_present", has_timestamps, "missing_timestamps", "Supply a timestamp index before rerunning the analysis.", None)

    status = "warning" if errors else "valid"
    if len(series) > 0 and (
        int(values.notna().sum()) == 0
        or (timestamps_present and invalid_timestamp_count == len(series))
    ):
        status = "invalid"
        for check in checks:
            if check["result"] == "fail":
                check["continued"] = False
        for item in errors:
            item["severity"] = "error"
            item["continued"] = False
    input_payload = {
        "dataset_name": dataset_name or (str(series.name) if series.name is not None else None),
        "data_source": _sanitize_data_source(data_source),
        "input_file_name": _sanitize_file_name(input_file_name),
        "input_checksum": _series_checksum(series),
        "observation_count": int(len(series)),
        "start_time": sorted_index[0].isoformat() if len(sorted_index) else None,
        "end_time": sorted_index[-1].isoformat() if len(sorted_index) else None,
        "cadence": cadence,
        "sampling_interval_seconds": interval,
        "value_column": str(series.name) if series.name is not None else None,
        "missing_value_count": missing_value_count,
        "duplicate_index_count": duplicate_count,
        "non_finite_value_count": non_finite_count,
        "timestamps_present": bool(has_timestamps),
        "timestamps_regular": regular,
    }
    validation = {
        "status": status,
        "checks": checks,
        "analysis_continued": status != "invalid",
    }
    return input_payload, validation, errors


def build_failure_evidence_record(
    *,
    validation: Mapping[str, Any] | None = None,
    input_metadata: Mapping[str, Any] | None = None,
    error: BaseException | str,
    entry_point: str = "programmatic",
    stage: str = "validation",
    code: str = "analysis_failed",
    configuration: Mapping[str, Any] | None = None,
    analyst_note: str | None = None,
) -> dict[str, Any]:
    """Build a canonical failure record without creating process results."""
    validation_payload = (
        dict(validation)
        if validation is not None
        else {
            "status": "invalid",
            "checks": [],
            "analysis_continued": False,
        }
    )
    effective_configuration = _effective_configuration(configuration)
    software, provenance_errors = _software_provenance(
        entry_point,
        effective_configuration,
    )
    failure_message = _redact_sensitive_text(error) or "Analysis failed."
    errors = list(provenance_errors)
    errors.append(
        _error_item(
            stage,
            code,
            failure_message,
            "error",
            False,
            "Correct the input or computation problem and rerun the analysis.",
        )
    )
    record = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "run_id": str(uuid.uuid4()),
        "analysis_timestamp_utc": _utc_now(),
        "software": software,
        "input": _sanitize_input_metadata(input_metadata or {}),
        "validation": _json_safe(validation_payload),
        "configuration": effective_configuration,
        "segmentation": {"status": "not_run", "reason": "failure_before_segmentation"},
        "process_assessment": {},
        "decision": {
            "state": "failure",
            "scope": None,
            "reason_codes": [code],
            "reason": failure_message,
            "supporting_checks": [],
            "limiting_checks": [code],
            "alternative_scope_decisions": [],
            "precedence": ["failure"],
        },
        "decomposition": {"status": "not_attempted", "reason": "failure_before_statistical_assessment"},
        "analyst_context": {
            "generated_narrative": None,
            "analyst_note": analyst_note,
            "manual_configuration_overrides": [],
            "adjusted_final_regime_accepted": None,
            "analysis_purpose": None,
            "downstream_use": None,
        },
        "recommendation": {
            "next_action": "correct_input_and_rerun",
            "required_information": [],
            "alternative_analysis": None,
            "input_correction": failure_message,
            "limitations": ["No process assessment was completed."],
        },
        "errors": errors,
    }
    assert_valid_evidence_record(record)
    return record


def _effective_configuration(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    configuration = _json_safe(ConfigurationManager.load_config())
    if overrides:
        configuration["runtime_overrides"] = _json_safe(dict(overrides))
    return configuration


def _segmentation_payload(
    full_series: pd.Series,
    *,
    raw_boundaries: Sequence[tuple[int, int]] | None,
    adjustment: Mapping[str, Any] | None,
    selected_boundaries: tuple[int, int] | None,
    selected_scope: str,
    advisor_model: str | None,
    selected_model: str | None,
    model_selection_source: str,
) -> dict[str, Any]:
    cadence = infer_cadence_from_series(full_series)
    required = resolve_minimum_segment_points(cadence=cadence, series=full_series)
    boundaries = [tuple(map(int, item)) for item in (raw_boundaries or [(0, len(full_series))])]
    adjustment_payload = dict(adjustment or build_adjusted_analysis_segment(
        full_series,
        segments=boundaries,
        min_points=required,
        half_life=float(ConfigurationManager.get("segmentation.final_segment_half_life", 30.0)),
        threshold=float(ConfigurationManager.get("segmentation.final_segment_weight_threshold", 0.95)),
        cadence=cadence,
    ))
    if selected_boundaries is None:
        selected_boundaries = tuple(adjustment_payload.get("selected_segment", boundaries[-1]))
    return {
        "status": "completed",
        "advisor_input_characteristics": {
            "observation_count": int(len(full_series)),
            "cadence": cadence,
        },
        "advisor_recommendation": advisor_model,
        "selected_pelt_cost_model": selected_model,
        "model_selection_source": model_selection_source,
        "effective_penalty": float(2 * np.log(max(len(full_series), 2))),
        "minimum_segment_size": required,
        "jump": 1,
        "ordered_change_points": [end for _, end in boundaries[:-1]],
        "raw_regime_boundaries": [list(item) for item in boundaries],
        "raw_regime_lengths": [end - start for start, end in boundaries],
        "full_series_scope": "full_series:0:%d" % len(full_series),
        "active_scope": selected_scope,
        "selected_regime": list(map(int, boundaries[-1])),
        "minimum_final_regime_length": required,
        "short_final_regime_detected": int(boundaries[-1][1] - boundaries[-1][0]) < required,
        "half_life_adjustment_applied": bool(adjustment_payload.get("is_adjusted")),
        "half_life": adjustment_payload.get("half_life"),
        "cumulative_weight_threshold": adjustment_payload.get("threshold"),
        "selected_lookback_length": adjustment_payload.get("lookback_points"),
        "adjusted_active_boundaries": list(map(int, selected_boundaries)),
        "crosses_regime_boundary_warning": (
            "adjusted window includes part of the preceding regime"
            if adjustment_payload.get("is_adjusted")
            else None
        ),
    }


def _decision_payload(
    process_assessment: Mapping[str, Any],
    selected_scope: str = "active_regime",
) -> dict[str, Any]:
    if selected_scope not in {"active_regime", "full_series"}:
        raise ValueError("selected_scope must be 'active_regime' or 'full_series'.")
    active = process_assessment.get(selected_scope) or {}
    suitability = active.get("decomposition_suitability") or {}
    classification = active.get("process_classification") or {}
    status = suitability.get("status")
    reason = str(suitability.get("reason") or "Process evidence was evaluated.")
    label = str(classification.get("label") or "unidentified")

    if label in {"persistence", "noise", "stochastic_persistence", "diffuse_noise"}:
        state = "stop"
        codes = ["process_class_requires_non_deterministic_model", f"process_class_{label}"]
    elif status == "unsuitable":
        state = "stop"
        codes = ["decomposition_unsuitable", f"process_class_{label}"]
    elif status == "indeterminate" or label in {"unidentified", "indeterminate"}:
        state = "qualify"
        codes = ["insufficient_or_contradictory_evidence"]
    elif status == "suitable":
        state = "proceed"
        codes = ["process_evidence_supports_decomposition"]
    else:
        state = "qualify"
        codes = ["process_status_unresolved"]

    alternatives = [
        {
            "scope": scope,
            "suitability_status": (assessment.get("decomposition_suitability") or {}).get("status"),
            "reason": (assessment.get("decomposition_suitability") or {}).get("reason"),
        }
        for scope, assessment in process_assessment.items()
        if scope != selected_scope
    ]
    return {
        "state": state,
        "scope": selected_scope,
        "reason_codes": codes,
        "reason": reason,
        "supporting_checks": active.get("evidence", {}),
        "limiting_checks": [] if state == "proceed" else codes,
        "alternative_scope_decisions": alternatives,
        "precedence": [state],
    }


def _decomposition_payload(
    decision: Mapping[str, Any],
    ssa_object: Any | None,
    grouping: Mapping[str, Sequence[int]] | None,
    window_history: Sequence[int] | None,
) -> dict[str, Any]:
    if decision.get("state") != "proceed":
        payload = {
            "status": "not_attempted",
            "reason": "not_attempted_after_%s" % decision.get("state"),
        }
        if ssa_object is not None:
            window = int(getattr(ssa_object, "_window", 0))
            series_length = len(getattr(ssa_object, "_series", []))
            payload.update(
                {
                    "window": window,
                    "window_selection_history": [
                        int(item) for item in (window_history or [window])
                    ],
                    "trajectory_dimensions": [
                        max(0, series_length - window + 1),
                        window,
                    ],
                }
            )
        return payload
    if ssa_object is None:
        return {"status": "not_attempted", "reason": "ssa_object_unavailable"}

    grouping_payload = {
        str(name): [int(index) for index in indices]
        for name, indices in (grouping or {}).items()
        if list(indices)
    }
    explained_variance: dict[str, float] = {}
    for name in grouping_payload:
        getter = getattr(ssa_object, "explained_variance_by_group", None)
        if callable(getter):
            try:
                explained_variance[name] = float(getter(name))
            except (ValueError, TypeError):
                continue
    window = int(getattr(ssa_object, "_window", 0))
    series_length = len(getattr(ssa_object, "_series", []))
    return {
        "status": "completed" if grouping_payload else "assessment_only",
        "window": window,
        "window_selection_history": [int(item) for item in (window_history or [window])],
        "trajectory_dimensions": [max(0, series_length - window + 1), window],
        "selected_signal_rank": sum(len(indices) for key, indices in grouping_payload.items() if key.casefold() != "noise"),
        "selected_residual_rank": len(grouping_payload.get("Noise", [])),
        "grouping_assignments": grouping_payload,
        "period_discovery": (
            ssa_object.get_process_analysis(
                verify_periodicity=bool(grouping_payload)
            ).to_dict().get("periodic_components", [])
            if hasattr(ssa_object, "get_process_analysis")
            else []
        ),
        "reconstruction_metrics": {
            "explained_variance_by_group": explained_variance,
            "durbin_watson": getattr(ssa_object, "_durbin_watson", None),
        },
        "residual_diagnostics": {
            "durbin_watson": getattr(ssa_object, "_durbin_watson", None),
        },
        "grouping_recruitment_history": [],
        "residual_variance_change_points": (
            list(ssa_object.get_variance_change_points())
            if grouping_payload and hasattr(ssa_object, "get_variance_change_points")
            else []
        ),
        "warnings": [],
    }


def build_evidence_record(
    series: pd.Series,
    *,
    process_assessment: Mapping[str, Any],
    full_series: pd.Series | None = None,
    input_series: pd.Series | None = None,
    ssa_object: Any | None = None,
    grouping: Mapping[str, Sequence[int]] | None = None,
    window_history: Sequence[int] | None = None,
    raw_boundaries: Sequence[tuple[int, int]] | None = None,
    selected_boundaries: tuple[int, int] | None = None,
    segment_adjustment: Mapping[str, Any] | None = None,
    advisor_model: str | None = None,
    selected_model: str | None = None,
    model_selection_source: str = "automatic",
    entry_point: str = "programmatic",
    dataset_name: str | None = None,
    data_source: str | None = None,
    input_file_name: str | None = None,
    generated_narrative: str | None = None,
    analyst_note: str | None = None,
    manual_configuration_overrides: Sequence[Mapping[str, Any]] | None = None,
    adjusted_final_regime_accepted: bool | None = None,
    analysis_purpose: str | None = None,
    downstream_use: Sequence[str] | str | None = None,
    configuration_overrides: Mapping[str, Any] | None = None,
    additional_errors: Sequence[Mapping[str, Any]] | None = None,
    selected_analysis_scope: str = "active_regime",
) -> dict[str, Any]:
    """Build one canonical, validated KMDS analysis-run record."""
    full = full_series if full_series is not None else series
    input_payload, validation, errors = inspect_series_input(
        input_series if input_series is not None else full,
        dataset_name=dataset_name,
        data_source=data_source,
        input_file_name=input_file_name,
    )
    effective_configuration = _effective_configuration(configuration_overrides)
    software, provenance_errors = _software_provenance(
        entry_point,
        effective_configuration,
    )
    errors.extend(provenance_errors)
    errors.extend(_json_safe(list(additional_errors or [])))

    assessment = _json_safe(dict(process_assessment))
    if "active_regime" not in assessment:
        assessment = {"active_regime": assessment}
    if validation["status"] == "invalid":
        validation_failures = [
            item.get("failure_code")
            for item in validation.get("checks", [])
            if item.get("failure_code")
        ]
        reason_codes = validation_failures or ["invalid_input"]
        decision = {
            "state": "failure",
            "scope": None,
            "reason_codes": reason_codes,
            "reason": "Input validation failed before statistical assessment could continue.",
            "supporting_checks": [],
            "limiting_checks": reason_codes,
            "alternative_scope_decisions": [],
            "precedence": ["failure"],
        }
        assessment = {}
        segmentation = {
            "status": "not_run",
            "reason": "invalid_input_before_segmentation",
        }
    else:
        decision = _decision_payload(assessment, selected_analysis_scope)
        segmentation = _segmentation_payload(
            full,
            raw_boundaries=raw_boundaries,
            adjustment=segment_adjustment,
            selected_boundaries=selected_boundaries,
            selected_scope=f"{selected_analysis_scope}:{selected_boundaries[0]}:{selected_boundaries[1]}"
            if selected_boundaries
            else selected_analysis_scope,
            advisor_model=advisor_model,
            selected_model=selected_model or advisor_model,
            model_selection_source=model_selection_source,
        )
    narrative = generated_narrative
    note_payload = {
        "generated_narrative": _redact_sensitive_text(narrative),
        "analyst_note": _redact_sensitive_text(analyst_note),
        "analyst_note_origin": "analyst" if analyst_note is not None else None,
        "manual_configuration_overrides": _json_safe(list(manual_configuration_overrides or [])),
        "adjusted_final_regime_accepted": adjusted_final_regime_accepted,
        "analysis_purpose": analysis_purpose,
        "downstream_use": downstream_use,
    }
    if decision["state"] == "failure":
        recommendation = {
            "next_action": "correct_input_and_rerun",
            "required_information": [],
            "alternative_analysis": None,
            "input_correction": "Correct every failed validation check, then rerun the analysis.",
            "limitations": ["No process assessment was completed."],
        }
    elif decision["state"] == "proceed":
        recommendation = {
            "next_action": "continue_decomposition",
            "required_information": [],
            "alternative_analysis": None,
            "input_correction": None,
            "limitations": ["The decision is evidence-guided and is not a calibrated probability."],
        }
    elif decision["state"] == "stop":
        recommendation = {
            "next_action": "stop_deterministic_decomposition",
            "required_information": [],
            "alternative_analysis": "Investigate a stochastic, count, anomaly, or domain-specific model appropriate to the process evidence.",
            "input_correction": None,
            "limitations": ["The retained scope does not support deterministic SSA reconstruction."],
        }
    else:
        recommendation = {
            "next_action": "collect_more_evidence",
            "required_information": ["A longer retained scope or evidence resolving contradictory diagnostics."],
            "alternative_analysis": "Use a descriptive or stochastic model while qualification remains unresolved.",
            "input_correction": None,
            "limitations": ["The available evidence is indeterminate or underpowered."],
        }

    record = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "run_id": str(uuid.uuid4()),
        "analysis_timestamp_utc": _utc_now(),
        "software": software,
        "input": input_payload,
        "validation": validation,
        "configuration": effective_configuration,
        "segmentation": _json_safe(segmentation),
        "process_assessment": assessment,
        "decision": decision,
        "decomposition": _json_safe(_decomposition_payload(decision, ssa_object, grouping, window_history)),
        "analyst_context": _json_safe(note_payload),
        "recommendation": recommendation,
        "errors": errors,
    }
    assert_valid_evidence_record(record)
    return record
