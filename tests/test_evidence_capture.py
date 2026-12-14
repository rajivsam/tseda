import json
import base64

import numpy as np
import pandas as pd
import pytest

from tseda.data_writers.kmds_writer import KMDSDataWriter, save_evidence_record
from tseda.decomposition.ssa_decomposition import SSADecomposition
from tseda.dataloader.kmds_data_loader import KMDSDataLoader
from tseda.evidence_capture import (
    EvidenceRecordValidationError,
    build_evidence_record,
    build_failure_evidence_record,
    validate_evidence_record,
)
from tseda.notebook_api import NotebookThreeStepAPI
import tseda.user_interface.ts_analyze_ui as ui


REQUIRED_NESTED_FIELDS = {
    "software": {"version", "source_commit", "python_version", "entry_point"},
    "input": {"observation_count", "input_checksum", "cadence"},
    "validation": {"status", "checks", "analysis_continued"},
    "configuration": {"window_selection", "grouping_heuristic", "process_classification"},
    "segmentation": {"status"},
    "decision": {"state", "scope", "reason_codes", "reason"},
    "analyst_context": {"generated_narrative", "analyst_note"},
    "recommendation": {"next_action", "limitations"},
}


def assert_complete_evidence_record(record: dict) -> None:
    assert validate_evidence_record(record) == []
    assert {"process_assessment", "decomposition", "errors"} <= record.keys()
    for section, expected_fields in REQUIRED_NESTED_FIELDS.items():
        assert expected_fields <= record[section].keys()
    assert record["software"]["entry_point"] in {
        "dash",
        "notebook_api",
        "programmatic",
    }
    assert record["input"]["observation_count"] > 0
    assert record["decision"]["state"] in {"proceed", "stop", "qualify", "failure"}


def _series(n: int = 96) -> pd.Series:
    return pd.Series(
        [20.0 + i * 0.1 + 2.0 * ((i % 12) / 12.0) for i in range(n)],
        index=pd.date_range("2024-01-01", periods=n, freq="D"),
        name="demand",
    )


def _assessment(status: str, label: str = "periodic") -> dict:
    evidence = {
        "sample_count": 96,
        "window": 12,
        "top_k_ratio": 0.8,
        "level_top_one_ratio": 0.5,
        "level_decay_slope": None,
        "level_decay_r_squared": None,
        "leading_eof_smoothness": None,
        "differenced_top_k_ratio": None,
        "differenced_top_one_ratio": None,
        "differenced_decay_slope": None,
        "adf_level_pvalue": None,
        "adf_trend_pvalue": None,
        "adf_difference_pvalue": None,
        "kpss_level_pvalue": None,
        "dominant_period": 12.0 if label == "periodic" else None,
        "dominant_period_strength": 0.7 if label == "periodic" else None,
        "monte_carlo_status": "not_run",
        "monte_carlo_percentile": None,
        "notes": [],
    }
    result = {
        "schema_version": "1.0",
        "scope": "active_regime",
        "process_classification": {
            "scope": "active_regime",
            "label": label,
            "subtype": None,
            "confidence": 0.9,
            "evidence": evidence,
        },
        "decomposition_suitability": {
            "scope": "active_regime",
            "status": status,
            "reason": f"test_{status}",
            "evidence": evidence,
        },
        "periodic_components": [],
        "persistent_components": [],
        "evidence": evidence,
    }
    return {"active_regime": result, "full_series": result}


@pytest.mark.parametrize(
    ("status", "label", "expected"),
    [
        ("suitable", "periodic", "proceed"),
        ("unsuitable", "stochastic_persistence", "stop"),
        ("indeterminate", "indeterminate", "qualify"),
    ],
)
def test_builds_distinct_decision_states(status, label, expected):
    record = build_evidence_record(
        _series(),
        process_assessment=_assessment(status, label),
        entry_point="programmatic",
    )

    assert record["decision"]["state"] == expected
    assert_complete_evidence_record(record)
    if expected != "proceed":
        assert record["decomposition"]["status"] == "not_attempted"


def test_failure_record_has_no_process_classification():
    record = build_failure_evidence_record(
        error="duplicate timestamps",
        code="duplicate_timestamps",
        stage="validation",
    )

    assert record["decision"]["state"] == "failure"
    assert record["process_assessment"] == {}
    assert record["validation"]["status"] == "invalid"
    assert validate_evidence_record(record) == []


def test_invalid_input_suppresses_supplied_process_assessment():
    invalid = pd.Series(
        [float("nan"), float("nan")],
        index=[None, None],
        name="invalid",
    )
    record = build_evidence_record(
        invalid,
        process_assessment=_assessment("suitable"),
        input_series=invalid,
    )

    assert record["validation"]["status"] == "invalid"
    assert record["decision"]["state"] == "failure"
    assert record["process_assessment"] == {}
    assert record["segmentation"]["status"] == "not_run"


def test_validation_rejects_unsupported_schema_major():
    record = build_evidence_record(
        _series(),
        process_assessment=_assessment("suitable"),
    )
    record["schema_version"] = "2.0"

    errors = validate_evidence_record(record)
    assert any("unsupported schema major" in item for item in errors)


def test_capture_preserves_raw_and_adjusted_segmentation():
    series = _series(120)
    raw_boundaries = [(0, 100), (100, 120)]
    record = build_evidence_record(
        series,
        process_assessment=_assessment("suitable"),
        raw_boundaries=raw_boundaries,
        segment_adjustment={
            "selected_segment": (10, 120),
            "segment_length": 110,
            "required_points": 90,
            "is_adjusted": True,
            "half_life": 30.0,
            "threshold": 0.95,
            "lookback_points": 90,
        },
        selected_boundaries=(10, 120),
    )

    segmentation = record["segmentation"]
    assert segmentation["raw_regime_boundaries"] == [[0, 100], [100, 120]]
    assert segmentation["adjusted_active_boundaries"] == [10, 120]
    assert segmentation["half_life_adjustment_applied"] is True
    assert segmentation["selected_lookback_length"] == 90
    assert segmentation["crosses_regime_boundary_warning"] == (
        "adjusted window includes part of the preceding regime"
    )


def test_input_capture_does_not_persist_source_path_or_credentials():
    record = build_evidence_record(
        _series(),
        process_assessment=_assessment("suitable"),
        data_source="/private/customer/input.csv?token=secret",
        input_file_name="/private/customer/data.csv?token=secret",
        analyst_note="Use token=secret only for this export.",
    )

    serialized = json.dumps(record)
    assert record["input"]["input_file_name"] == "data.csv"
    assert record["input"]["data_source"] == "input.csv"
    assert "secret" not in serialized
    assert "/private/customer" not in serialized
    assert "/home/" not in serialized


def test_notebook_build_validate_serialize_and_save_api(tmp_path, monkeypatch):
    api = NotebookThreeStepAPI(_series(), window=12, apply_window_refinement=False)
    record = api.build_evidence_record(
        dataset_name="synthetic",
        analyst_note="Review with operations.",
        analysis_purpose="regime study",
    )

    assert api.validate_evidence_record(record) == []
    assert json.loads(api.serialize_evidence_record(record))["run_id"] == record["run_id"]

    captured = {}

    def fake_save(payload, destination):
        captured["payload"] = payload
        captured["destination"] = str(destination)
        return {"run_id": payload["run_id"], "destination": str(destination)}

    monkeypatch.setattr(
        "tseda.data_writers.kmds_writer.save_evidence_record",
        fake_save,
    )
    destination = tmp_path / "analysis.xml"
    result = api.save_evidence_record(destination, record=record)
    assert result["run_id"] == record["run_id"]
    assert captured["destination"] == str(destination)


def test_schema_validator_reports_missing_fields():
    from tseda.evidence_capture import assert_valid_evidence_record

    with pytest.raises(EvidenceRecordValidationError):
        assert_valid_evidence_record({})


def test_kmds_round_trip_and_legacy_observation_compatibility(tmp_path):
    path = tmp_path / "analysis.rdf"
    first = build_evidence_record(
        _series(),
        process_assessment=_assessment("suitable"),
        dataset_name="first",
    )
    second = build_evidence_record(
        _series(),
        process_assessment=_assessment("unsuitable", "diffuse_noise"),
        dataset_name="second",
    )

    save_evidence_record(first, path)
    save_evidence_record(second, path)
    KMDSDataWriter(str(path)).add_exploratory_obs("Legacy analyst note", str(path))

    loader = KMDSDataLoader(str(path))
    assert [item["run_id"] for item in loader.load_analysis_records()] == [
        first["run_id"],
        second["run_id"],
    ]
    findings = loader.load_exploratory_obs()
    assert findings.iloc[-1]["finding_type"] == "legacy_unstructured"
    assert findings.iloc[-1]["finding"] == "Legacy analyst note"


def test_failed_existing_kb_write_leaves_original_file_unchanged(tmp_path, monkeypatch):
    path = tmp_path / "analysis.rdf"
    original = b"original-kb"
    path.write_bytes(original)

    class _Observation:
        def __init__(self, namespace):
            self.finding = None

    class _Workflow:
        has_exploratory_observations = []

    class _Ontology:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def save(self, file, format):
            raise OSError("simulated write failure")

    writer = KMDSDataWriter.__new__(KMDSDataWriter)
    writer._file_path = str(path)
    writer._onto = _Ontology()
    monkeypatch.setattr(writer, "_get_workflow", lambda: _Workflow())
    monkeypatch.setattr("tseda.data_writers.kmds_writer.ExploratoryObservation", _Observation)

    record = build_evidence_record(
        _series(),
        process_assessment=_assessment("suitable"),
    )
    with pytest.raises(OSError, match="simulated write failure"):
        writer.add_evidence_record(record)

    assert path.read_bytes() == original


def test_missing_optional_diagnostics_remain_absent_states():
    record = build_evidence_record(
        _series(),
        process_assessment=_assessment("indeterminate", "indeterminate"),
    )

    evidence = record["process_assessment"]["active_regime"]["evidence"]
    assert evidence["adf_level_pvalue"] is None
    assert evidence["monte_carlo_status"] == "not_run"
    assert evidence["monte_carlo_percentile"] is None


def test_automatic_and_analyst_configuration_sources_are_distinct():
    api = NotebookThreeStepAPI(_series(), window=12, apply_window_refinement=False)
    api.set_window(10, apply_window_refinement=False)
    api.set_grouping(
        {
            "Trend": [0],
            "Seasonality": [1, 2],
            "Noise": list(range(3, 10)),
        }
    )

    record = api.build_evidence_record()
    overrides = record["analyst_context"]["manual_configuration_overrides"]
    assert any(
        item["setting"] == "ssa_window"
        and item["source"] == "analyst"
        and item["value"] == 10
        for item in overrides
    )
    assert any(
        item["setting"] == "reconstruction_grouping"
        and item["source"] == "analyst"
        for item in overrides
    )
    assert record["segmentation"]["model_selection_source"] == "not_applicable_full_series"


def test_dash_and_notebook_capture_same_analysis_payload(monkeypatch):
    series = _series(120).rename("value")
    csv_payload = series.rename("value").rename_axis("timestamp").reset_index().to_csv(
        index=False
    )
    uploaded_file = {
        "filename": "parity.csv",
        "contents": (
            "data:text/csv;base64,"
            + base64.b64encode(csv_payload.encode("utf-8")).decode("ascii")
        ),
    }
    series = ui.parse_uploaded_series(
        contents=uploaded_file["contents"],
        filename=uploaded_file["filename"],
        max_file_lines=ui.MAX_FILE_LINES,
    )
    assert series is not None
    api = NotebookThreeStepAPI(series, window=12, apply_window_refinement=False)
    api.suggest_grouping()
    notebook_record = api.build_evidence_record(
        dataset_name="value",
        full_series=series,
        analyst_note="same note",
        entry_point="dash",
        data_source="uploaded_file",
        input_file_name="parity.csv",
    )

    monkeypatch.setattr(ui, "series", series)
    monkeypatch.setattr(ui, "window_size", 12)
    monkeypatch.setattr(ui, "ssa_obj", api._ensure_ssa())
    ui_record = ui.build_ui_evidence_record(
        observations="same note",
        uploaded_file=uploaded_file,
    )

    for field in (
        "input",
        "process_assessment",
        "decision",
        "decomposition",
        "configuration",
    ):
        assert ui_record[field] == notebook_record[field]


def test_ui_evidence_capture_reuses_completed_ssa_when_global_window_is_stale(monkeypatch):
        active = _series(8).rename("value")
        full = pd.concat(
            [_series(4).rename("before"), active.rename("before")],
            ignore_index=False,
        )
        full.index = pd.date_range("2024-01-01", periods=len(full), freq="D")
        active.index = full.index[-len(active):]

        csv_payload = full.rename("value").rename_axis("timestamp").reset_index().to_csv(
            index=False
        )
        uploaded_file = {
            "filename": "short-regime.csv",
            "contents": (
                "data:text/csv;base64,"
                + base64.b64encode(csv_payload.encode("utf-8")).decode("ascii")
            ),
        }

        completed_ssa = SSADecomposition(active, 4)
        completed_ssa.set_reconstruction({"Noise": [0, 1, 2, 3]})
        monkeypatch.setattr(ui, "source_series", full)
        monkeypatch.setattr(ui, "series", active)
        monkeypatch.setattr(ui, "window_size", 12)
        monkeypatch.setattr(ui, "ssa_obj", completed_ssa)

        record = ui.build_ui_evidence_record(
            uploaded_file=uploaded_file,
            segment_selection={"analysis_mode": "active_regime", "segment_index": 1},
        )

        assert record["decomposition"]["window"] == 4
        assert record["decomposition"]["window_selection_history"] == [4]
        assert record["decision"]["scope"] == "active_regime"
