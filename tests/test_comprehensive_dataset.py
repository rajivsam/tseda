import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tseda.config.config_loader import ConfigurationManager
from tseda.dataloader.kmds_data_loader import KMDSDataLoader
from tseda.notebook_api import NotebookThreeStepAPI, generate_test_dataset_report, load_series_from_csv
from tseda.segmentation.pelt_segmentation import (
    build_adjusted_analysis_segment,
    infer_cadence_from_series,
    resolve_minimum_segment_points,
)

DATASETS = [
    ("coffee_prices", "data/coffee_prices.csv"),
    ("trimmed_biomass", "data/trimmed_biomass - generated_biomass_MW_series.csv"),
    ("monthly_car_sales", "data/monthly-car-sales.csv"),
    ("uci_air_quality_hourly_co", "data/uci_air_quality_hourly_co.csv"),
    ("ticket_resolution_hourly_nyc311", "data/ticket_resolution_hourly_nyc311.csv"),
    ("hyndman_arrivals_quarterly_japan", "data/hyndman_arrivals_quarterly_japan.csv"),
    ("hyndman_goog_daily_close", "data/hyndman_goog_daily_close.csv"),
    ("hyndman_hyndsight_daily_pageviews", "data/hyndman_hyndsight_daily_pageviews.csv"),
    ("hyndman_sunspot_monthly_area", "data/hyndman_sunspot_monthly_area.csv"),
    ("hyndman_usconsumption_quarterly_consumption", "data/hyndman_usconsumption_quarterly_consumption.csv"),
]

GROUND_TRUTH = {
    "coffee_prices": {"class": "persistence"},
    "trimmed_biomass": {"class": "structure"},
    "monthly_car_sales": {"class": "structure", "period": 12.0},
    "uci_air_quality_hourly_co": {"class": "structure", "period": 24.0},
    "ticket_resolution_hourly_nyc311": {"class": "structure", "period": 24.0},
    "hyndman_arrivals_quarterly_japan": {"class": "structure", "period": 4.0},
    "hyndman_goog_daily_close": {"class": "persistence"},
    "hyndman_hyndsight_daily_pageviews": {"class": "structure", "period": 7.0},
    "hyndman_sunspot_monthly_area": {"class": "structure", "period": 132.0},
    "hyndman_usconsumption_quarterly_consumption": {"class": "structure"},
}

WHITE_NOISE_CONTROL = ("white_noise_data", Path("data/white_noise_data.csv"))
WHITE_NOISE_CONTROL_SHA256 = (
    "4a37f8baff61b44fac3b03722b89fbe9c23007d5fb1a3b6bd43e59165e8e90b6"
)


def _compute_ui_segment_boundaries(total_points: int, segment_count: int) -> list[tuple[int, int]]:
    """Mirror the UI's boundary logic for the selected analysis segment."""
    if total_points <= 0:
        return []

    cap = max(1, int(segment_count))
    cap = min(cap, 5)
    if cap <= 1:
        return [(0, total_points)]

    boundaries = []
    for idx in range(cap):
        start = idx * (total_points // cap)
        end = total_points if idx == cap - 1 else (idx + 1) * (total_points // cap)
        boundaries.append((start, end))
    return boundaries


def _resolve_ui_analysis_segment(series: pd.Series) -> pd.Series:
    """Return the same final-regime segment that the UI uses for decomposition."""
    cadence = infer_cadence_from_series(series)
    min_points = resolve_minimum_segment_points(cadence=cadence)
    segment_count = max(1, min(5, len(series) // max(1, min_points)))
    boundaries = _compute_ui_segment_boundaries(len(series), segment_count)
    if not boundaries:
        return series

    last_index = len(boundaries) - 1
    selected_start, selected_end = boundaries[last_index]
    half_life = float(ConfigurationManager.get("segmentation.final_segment_half_life", 30.0))
    threshold = float(ConfigurationManager.get("segmentation.final_segment_weight_threshold", 0.95))
    adjustment = build_adjusted_analysis_segment(
        series.to_numpy(),
        segments=boundaries,
        min_points=min_points,
        half_life=half_life,
        threshold=threshold,
        cadence=cadence,
    )
    if adjustment.get("is_adjusted") and last_index == len(boundaries) - 1:
        selected_start, selected_end = adjustment["selected_segment"]

    return series.iloc[selected_start:selected_end]


def _has_component(explained_variance: dict[str, float], component_name: str) -> bool:
    return float(explained_variance.get(component_name, 0.0)) > 0.0


def _change_point_summary(change_points: dict[str, list[int]], has_seasonality: bool = False) -> str:
    labels = []
    if change_points.get("trend"):
        labels.append("trend")
    if change_points.get("seasonal_amplitude"):
        labels.append("amplitude")
    if has_seasonality and change_points.get("seasonal_phase"):
        labels.append("phase")
    return ", ".join(labels) if labels else "none"


def test_comprehensive_dataset_test(tmp_path: Path):
    assert len(DATASETS) == 10
    assert WHITE_NOISE_CONTROL[0] not in {name for name, _ in DATASETS}

    results: list[dict[str, object]] = []
    evidence_run_ids: list[str] = []
    evidence_path = tmp_path / "comprehensive_evidence.rdf"
    output_dir = Path(
        os.getenv("COMPREHENSIVE_TEST_OUTPUT", str(tmp_path / "comprehensive_test"))
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    for name, dataset_path in DATASETS:
        series = load_series_from_csv(dataset_path)
        assert not series.empty, f"Dataset {name} produced an empty time series."

        analysis_series = _resolve_ui_analysis_segment(series)
        full_api = NotebookThreeStepAPI(series)
        full_process = full_api._ensure_ssa().get_process_analysis(
            scope="full_series",
            verify_periodicity=True,
        )
        api = NotebookThreeStepAPI(analysis_series)
        suitability = api.get_suitability_result()
        active_process = api._ensure_ssa().get_process_analysis(
            scope="active_regime",
            verify_periodicity=True,
        )

        result: dict[str, object] = {
            "dataset": name,
            "full_samples": len(series),
            "active_samples": len(analysis_series),
            "full_process_class": full_process.process_classification.label,
            "active_process_class": active_process.process_classification.label,
            "full_periods": ", ".join(
                f"{component.period:.2f}"
                for component in full_process.periodic_components
            ),
            "active_periods": ", ".join(
                f"{component.period:.2f}"
                for component in active_process.periodic_components
            ),
            "window": api.get_window(),
            "suitability_passed": suitability.is_suitable,
            "top_k_ratio": suitability.top_k_ratio,
            "top_k": suitability.top_k,
            "threshold": suitability.threshold,
            "variance_scope": "active_regime",
            "variance_change_points": [],
            "variance_change_times": [],
        }

        expected = GROUND_TRUTH[name]
        assert full_process.process_classification.label == expected["class"]
        expected_period = expected.get("period")
        if expected_period is not None:
            assert any(
                abs(component.period - float(expected_period)) / float(expected_period) <= 0.15
                for component in full_process.periodic_components
            ), f"{name} missing full-series period {expected_period}"

        if suitability.is_suitable:
            grouping_autotune = api.suggest_grouping_with_window_autotune()
            assert isinstance(grouping_autotune.grouping, dict)
            assert isinstance(grouping_autotune.dw_in_range, bool)
            assert isinstance(grouping_autotune.windows_tried, list)
            assert grouping_autotune.initial_window >= 1
            assert grouping_autotune.final_window >= grouping_autotune.initial_window

            if grouping_autotune.grouping:
                reconstructed = api.get_reconstruction_metadata(auto_suggest_if_missing=False)
                explained_variance = reconstructed["explained_variance_percent"]
                change_points = api.get_change_points(auto_suggest_if_missing=False)
                components = api.export_components_dataframe(auto_suggest_if_missing=False)
                variance_change_points = api.get_variance_change_points(
                    auto_suggest_if_missing=False
                )
                variance_change_times = api.get_variance_change_point_timestamps(
                    auto_suggest_if_missing=False
                )

                spectral_signal_explained = float(
                    sum(
                        value
                        for name, value in explained_variance.items()
                        if str(name).casefold() != "noise"
                    )
                )
                spectral_noise_explained = float(
                    explained_variance.get("Noise", 0.0)
                )
                signal_explained = float(
                    reconstructed[
                        "observation_scale_explained_variance_percent"
                    ]
                )
                noise_explained = float(
                    reconstructed[
                        "observation_scale_unexplained_variance_percent"
                    ]
                )
                assert signal_explained + noise_explained == pytest.approx(100.0)

                has_seasonality = _has_component(explained_variance, "Seasonality")
                result.update(
                    {
                        "trend": "\u2714" if _has_component(explained_variance, "Trend") else "\u2013",
                        "seasonality": "\u2714" if has_seasonality else "\u2013",
                        "persistence": "\u2714"
                        if _has_component(explained_variance, "Persistence")
                        else "\u2013",
                        "signal_explained": signal_explained,
                        "noise_explained": noise_explained,
                        "spectral_signal_explained": spectral_signal_explained,
                        "spectral_noise_explained": spectral_noise_explained,
                        "durbin_watson": float(reconstructed.get("durbin_watson", float("nan")))
                        if reconstructed.get("durbin_watson") is not None
                        else None,
                        "change_points": _change_point_summary(change_points, has_seasonality),
                        "component_rows": len(components),
                        "variance_change_points": variance_change_points,
                        "variance_change_times": [
                            str(timestamp) for timestamp in variance_change_times
                        ],
                    }
                )
            else:
                result.update(
                    {
                        "trend": "n/a",
                        "seasonality": "n/a",
                        "persistence": "n/a",
                        "signal_explained": 0.0,
                        "noise_explained": 0.0,
                        "spectral_signal_explained": 0.0,
                        "spectral_noise_explained": 0.0,
                        "durbin_watson": None,
                        "change_points": "none",
                    "component_rows": len(analysis_series),
                    }
                )
        else:
            result.update(
                {
                    "trend": "rejected",
                    "seasonality": "rejected",
                    "persistence": "rejected",
                    "signal_explained": 0.0,
                    "noise_explained": 0.0,
                    "spectral_signal_explained": 0.0,
                    "spectral_noise_explained": 0.0,
                    "durbin_watson": None,
                    "change_points": "rejected",
                    "component_rows": len(analysis_series),
                }
            )

        cadence = infer_cadence_from_series(series)
        segment_count = max(
            1,
            min(
                5,
                len(series)
                // max(1, resolve_minimum_segment_points(cadence=cadence)),
            ),
        )
        boundaries = _compute_ui_segment_boundaries(len(series), segment_count)
        evidence_record = api.build_evidence_record(
            full_series=series,
            raw_boundaries=boundaries,
            selected_boundaries=boundaries[-1],
            dataset_name=name,
            data_source="repository_benchmark",
            input_file_name=dataset_path,
            analysis_purpose="comprehensive benchmark validation",
            downstream_use="regression test evidence",
        )
        assert evidence_record["input"]["dataset_name"] == name
        assert evidence_record["input"]["observation_count"] == len(series)
        assert evidence_record["process_assessment"]["full_series"][
            "process_classification"
        ]["label"] == expected["class"]
        assert evidence_record["process_assessment"]["active_regime"]
        saved = api.save_evidence_record(evidence_path, record=evidence_record)
        assert saved["run_id"] == evidence_record["run_id"]
        evidence_run_ids.append(evidence_record["run_id"])
        results.append(result)

    assert len(results) == len(DATASETS)
    assert any(not row["suitability_passed"] for row in results), (
        "Expected at least one dataset to fail the suitability gate."
    )
    for row in results:
        if row["suitability_passed"] and row["trend"] != "n/a":
            assert row["signal_explained"] + row["noise_explained"] == pytest.approx(
                100.0
            )
    assert any(
        row["change_points"] != "none" and row["change_points"] != "rejected"
        for row in results
    )
    loaded_records = KMDSDataLoader(str(evidence_path)).load_analysis_records()
    assert [record["run_id"] for record in loaded_records] == evidence_run_ids

    output_csv = output_dir / "comprehensive_dataset_results.csv"
    output_markdown = output_dir / "comprehensive_dataset_results.md"
    pd.DataFrame(results).to_csv(output_csv, index=False)

    markdown_lines = [
        "| Dataset | Full Process | Active Process | Full Periods | Variance Change-Points | Trend | Seasonality | Persistence | Signal Explained | Noise | Durbin\u2013Watson |",
        "|---|---|---|---|---|---|---|---|---:|---:|---:|",
    ]
    for row in results:
        markdown_lines.append(
            "| {dataset} | {full_process} | {active_process} | {periods} | {variance_changes} | {trend} | {seasonality} | {persistence} | {signal_explained:.2f} | {noise_explained:.2f} | {durbin_watson} |".format(
                **{
                    "dataset": row["dataset"],
                    "full_process": row["full_process_class"],
                    "active_process": row["active_process_class"],
                    "periods": row["full_periods"] or "\u2014",
                    "variance_changes": (
                        (
                            f"{len(row['variance_change_times'])} "
                            f"({row['variance_change_times'][0]} \u2192 "
                            f"{row['variance_change_times'][-1]})"
                            if len(row["variance_change_times"]) > 1
                            else f"1 ({row['variance_change_times'][0]})"
                        )
                        if row["variance_change_times"]
                        else "not evaluated"
                        if row["suitability_passed"] is False
                        else "none"
                    ),
                    "trend": row["trend"],
                    "seasonality": row["seasonality"],
                    "persistence": row["persistence"],
                    "signal_explained": float(row["signal_explained"]),
                    "noise_explained": float(row.get("noise_explained", 0.0)),
                    "durbin_watson": row["durbin_watson"] if row["durbin_watson"] is not None else "n/a",
                }
            )
        )
    output_markdown.write_text("\n".join(markdown_lines))

    metadata_lines = [
        "# Comprehensive Dataset Results Metadata",
        "",
        "Field | Description | Computation / Input",
        "--- | --- | ---",
        "dataset | Identifier for the dataset being tested. | This is an input.",
        "full_samples | Number of rows in the full time series. | Derived from the loaded series.",
        "active_samples | Number of rows in the active regime. | Derived from shared segmentation logic.",
        "full_process_class | Process classification for the full series. | Derived from process-aware SSA diagnostics.",
        "active_process_class | Process classification for the active regime. | Derived from process-aware SSA diagnostics.",
        "full_periods | Verified full-series periods. | Derived from verified SSA pairs and cadence evidence.",
        "active_periods | Verified active-regime periods. | Derived from verified SSA pairs and cadence evidence.",
        "variance_change_points | Zero-based residual-variance change-point indices. | Derived from PELT on process-appropriate residuals.",
        "variance_change_times | Timestamps for residual-variance changes. | Derived by mapping change-point indices to the active-regime index.",
        "window | Window size suggested or used by the API. | Derived from the API's internal suitability and window selection logic.",
        "suitability_passed | Whether the series passed the suitability gate. | Derived from `api.get_suitability_result().is_suitable`.",
        "top_k_ratio | Ratio used to determine the top-k reconstruction components. | Derived from the suitability result returned by the API.",
        "top_k | Number of top components selected for reconstruction. | Derived from the suitability result returned by the API.",
        "threshold | Suitability threshold value for the dataset. | Derived from the suitability result returned by the API.",
        "trend | Whether a Trend component was identified in the reconstruction. | Derived from the explained variance output; checks if `Trend` variance percent is greater than zero.",
        "seasonality | Whether a Seasonality component was identified. | Derived from the explained variance output; checks if `Seasonality` variance percent is greater than zero.",
        "persistence | Whether a stochastic low-frequency Persistence component was identified. | Derived from spectral component shares.",
        "variance_scope | Scope of the reconstruction variance metric. | Set to `active_regime`; these values are not directly comparable with full-series metrics.",
        "signal_explained | Observation-scale reconstruction variance explained by the Trend and Seasonality groups. | `100 * (1 - RSS / TSS)` on the SSA-preprocessed active-regime series; Noise and Persistence are excluded.",
        "noise_explained | Observation-scale reconstruction variance not explained by all non-noise groups. | `100 - signal_explained`; negative values are preserved.",
        "spectral_signal_explained | Spectral signal share from eigenvalue-derived component attribution. | Sum of non-noise group shares in `reconstructed['explained_variance_percent']`.",
        "spectral_noise_explained | Spectral noise share from eigenvalue-derived component attribution. | Noise group share in `reconstructed['explained_variance_percent']`.",
        "durbin_watson | Durbin\u2013Watson statistic for reconstructed residuals. | Derived from `reconstructed.get('durbin_watson')` when reconstruction metadata is available.",
        "change_points | Summary of detected change points in trend and seasonal behavior. | Derived from `api.get_change_points()` and formatted as a summary string.",
        "component_rows | Number of component rows returned by the API when components are exported. | Derived from the length of the component DataFrame or the original series if the grouping was rejected.",
        "",
        "For fields labeled as input, the value is directly produced by the dataset or series load process. For derived fields, the value is computed by the API or by aggregating its output.",
    ]
    output_metadata = output_dir / "results_meta-data.md"
    output_metadata.write_text("\n".join(metadata_lines))

    assert output_csv.exists()
    assert output_markdown.exists()
    assert output_metadata.exists()


def test_white_noise_negative_control(tmp_path: Path):
    name, dataset_path = WHITE_NOISE_CONTROL
    assert hashlib.sha256(dataset_path.read_bytes()).hexdigest() == WHITE_NOISE_CONTROL_SHA256

    series = load_series_from_csv(dataset_path)
    api = NotebookThreeStepAPI(series)
    full_process = api._ensure_ssa().get_process_analysis(scope="full_series")
    suitability = api.get_suitability_result()

    assert len(series) == 720
    assert full_process.process_classification.label == "noise"
    assert suitability.is_suitable is False
    assert not full_process.periodic_components
    assert not api.get_grouping()

    record = {
        "evidence_type": "synthetic_negative_control",
        "execution": "single_shot",
        "dataset": name,
        "artifact": str(dataset_path),
        "sha256": WHITE_NOISE_CONTROL_SHA256,
        "generator": "np.random.normal(loc=0, scale=1, size=720) with an hourly index",
        "sample_count": len(series),
        "sampling_start": str(series.index[0]),
        "sampling_end": str(series.index[-1]),
        "producing_test": (
            "PYTHONPATH=src pytest "
            "tests/test_comprehensive_dataset.py::test_white_noise_negative_control -q"
        ),
        "process_classification": full_process.process_classification.label,
        "suitability_passed": suitability.is_suitable,
        "suitability_status": suitability.status,
        "suitability_reason": suitability.reason,
        "retained_components": [],
        "verified_periods": [],
        "recommendation": (
            "Stop deterministic SSA reconstruction; consider a noise-oriented, "
            "stochastic, count, anomaly, or domain-specific model as appropriate."
        ),
        "replicated_factorial_inclusion": False,
    }

    output_dir = Path(
        os.getenv("COMPREHENSIVE_TEST_OUTPUT", str(tmp_path / "comprehensive_test"))
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "white_noise_control_results.json").write_text(
        json.dumps(record, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "white_noise_control_results.md").write_text(
        "\n".join(
            [
                "# White-noise negative control",
                "",
                "Single-shot synthetic package guardrail; not an observational "
                "dataset and not part of the 6,000-cell replicated simulation baseline.",
                "",
                "| Field | Result |",
                "|---|---|",
                f"| Artifact SHA-256 | `{WHITE_NOISE_CONTROL_SHA256}` |",
                f"| Samples | {len(series)} |",
                f"| Sampling | {series.index[0]} to {series.index[-1]} |",
                f"| Process classification | `{full_process.process_classification.label}` |",
                f"| Suitability | `{suitability.status}` |",
                "| Retained deterministic components | none |",
                "| Verified periods | none |",
                f"| Recommendation | {record['recommendation']} |",
                "",
                f"Producing test: `{record['producing_test']}`.",
                "",
            ]
        ),
        encoding="utf-8",
    )


@pytest.mark.publication
def test_generate_test_dataset_report(tmp_path: Path):
    output_file = tmp_path / "dataset_report.md"
    generated = generate_test_dataset_report(output_file)

    assert generated == output_file
    assert output_file.exists()

    content = output_file.read_text(encoding="utf-8")
    assert "# Test dataset report" in content
    assert "## Dataset summary" in content
    assert "10 real-world series" in content
    assert "coffee_prices" in content
    assert "hyndman_goog_daily_close" in content
    assert "| Dataset | Full Process | Active Process | Full Periods | Variance Change-Points | Trend | Seasonality | Persistence | Variance Explained (%) | Noise Variance (%) | Durbin-Watson |" in content
    assert "| hyndman_goog_daily_close | persistence | persistence | \u2014 | not applicable | rejected | rejected" in content
    monthly_row = next(
        line for line in content.splitlines() if line.startswith("| monthly_car_sales |")
    )
    assert "| structure |" in monthly_row
    assert "12.00" in monthly_row
    assert "## Ground-truth due diligence" in content
    assert "## Scope and suitability terminology" in content
    assert "**Active Process**" in content
    assert "`unidentified` means" in content
    assert "## Unidentified and unsuitable cases in this run" in content
    assert "white_noise_data" not in content
    assert "White-noise negative control" not in content
    assert "| Dataset | Expected Process | Produced Process | Expected Period | Produced Period | Comparison |" in content
    assert "| hyndman_goog_daily_close | persistence | persistence | \u2014 | \u2014 | Matches |" in content
    goog_row = next(
        line
        for line in content.splitlines()
        if line.startswith("| hyndman_goog_daily_close |")
        and "Expected Period" not in line
    )
    assert "| not applicable | rejected | rejected |" in goog_row

    assert "| monthly_car_sales | structure | structure | 12.00 | 12.00 | Matches |" in content
    car_row = next(
        line
        for line in content.splitlines()
        if line.startswith("| monthly_car_sales | structure |")
    )
    assert "| \u2713 |" in car_row
    assert "pareidolia" in content
    assert "This tool is not the right exploration choice" in content
