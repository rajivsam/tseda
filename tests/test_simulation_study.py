import importlib.util
from pathlib import Path
import sys
import json

import numpy as np
import pandas as pd
import pytest

from tseda.dataloader.kmds_data_loader import KMDSDataLoader
from tseda.notebook_api import NotebookThreeStepAPI

pytestmark = pytest.mark.publication

MODULE_PATH = Path(__file__).parents[1] / "experiments" / "run_simulation_study.py"
SPEC = importlib.util.spec_from_file_location("run_simulation_study", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

build_cases = MODULE.build_cases
run_case = MODULE.run_case
summarize = MODULE.summarize
write_latex_summary = MODULE.write_latex_summary
write_markdown_summary = MODULE.write_markdown_summary
_case_key = MODULE._case_key
_load_checkpoint = MODULE._load_checkpoint
_append_checkpoint = MODULE._append_checkpoint
validate_checkpoint = MODULE.validate_checkpoint
simulate = MODULE.simulate


def test_simulation_study_smoke_outputs_are_complete(tmp_path: Path) -> None:
    cases = build_cases(
        replications=1,
        sample_lengths=(60,),
        snr_levels=(5.0,),
    )
    rows = [row for case in cases for row in run_case(case)]
    results = pd.DataFrame(rows)
    summary = summarize(results)
    evidence_path = tmp_path / "simulation_evidence.rdf"
    evidence_run_ids = []
    for case in cases:
        simulated = simulate(case)
        api = NotebookThreeStepAPI(simulated.observed)
        record = api.build_evidence_record(
            dataset_name=f"{case.scenario}:{case.subtype}:{case.replication}",
            data_source="synthetic_simulation",
            analysis_purpose="simulation-study process classification",
            downstream_use="simulation validation",
        )
        assert record["input"]["observation_count"] == case.sample_length
        assert record["decision"]["state"] in {"proceed", "stop", "qualify"}
        saved = api.save_evidence_record(evidence_path, record=record)
        evidence_run_ids.append(saved["run_id"])

    assert len(cases) == 7
    assert len(results) == len(cases)
    assert set(results["method"]) == {"tseda"}
    assert np.isfinite(results["false_positive_seasonality"]).all()
    assert np.isfinite(results["decision_proceed"]).all()
    assert np.isfinite(results["decision_stop"]).all()
    assert np.isfinite(results["decision_qualify"]).all()
    evidence_payload = results["evidence_record"].dropna()
    assert len(evidence_payload) == len(results)
    for payload in evidence_payload:
        record = json.loads(payload)
        assert record["decision"]["state"] in {"proceed", "stop", "qualify", "failure"}
        assert record["schema_version"] == "1.0"
    assert summary["replications"].eq(1).all()

    markdown_path = tmp_path / "summary.md"
    latex_path = tmp_path / "summary.tex"
    write_markdown_summary(summary, markdown_path, replications=1)
    write_latex_summary(summary, latex_path)

    assert markdown_path.read_text(encoding="utf-8").startswith(
        "# Synthetic Data Study Results"
    )
    assert "\\begin{tabular}" in latex_path.read_text(encoding="utf-8")
    assert [
        record["run_id"]
        for record in KMDSDataLoader(str(evidence_path)).load_analysis_records()
    ] == evidence_run_ids


def test_benchmark_manifest_has_complete_ten_dataset_provenance() -> None:
    manifest_path = Path("data/comprehensive_test/benchmark_manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["benchmark_scope"] == "ten-real-world-series"
    assert len(manifest["datasets"]) == 10
    for dataset in manifest["datasets"]:
        assert dataset["retained_artifact"]
        assert dataset["source_location"]
        assert dataset["cadence"]
        assert dataset["observation_count"] > 0
        assert dataset["expectation_class"] in manifest["expectation_classes"]
        assert dataset["expectation_basis"]


def test_random_walk_drift_and_trend_only_boundary_cases() -> None:
    random_walk = build_cases(
        replications=1,
        sample_lengths=(60,),
        snr_levels=(5.0,),
    )
    drift_case = next(case for case in random_walk if case.subtype == "random_walk_drift")
    drift_series = simulate(drift_case)
    drift_estimate = MODULE.estimate_tseda(drift_series)

    trend_case = next(case for case in random_walk if case.subtype == "trend_only")
    trend_series = simulate(trend_case)

    assert drift_estimate.process_classification in {
        "stochastic_persistence",
        "indeterminate",
    }
    assert drift_estimate.verified_period is False
    assert drift_estimate.decision_state in {"stop", "qualify"}
    assert trend_series.has_trend is True
    assert trend_series.has_seasonality is False


def test_simulation_checkpoint_can_be_resumed(tmp_path: Path) -> None:
    case = build_cases(replications=1, sample_lengths=(60,), snr_levels=(5.0,))[0]
    checkpoint_path = tmp_path / "raw.csv"
    rows = run_case(case)
    _append_checkpoint(rows, checkpoint_path)

    checkpoint = _load_checkpoint(checkpoint_path)

    assert len(checkpoint) == 1
    assert {_case_key(row) for _, row in checkpoint.iterrows()} == {
        ("null_control", "ar1", 60, None, 0)
    }
    validate_checkpoint(checkpoint, [case])
