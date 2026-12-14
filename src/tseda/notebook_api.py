"""Notebook-oriented API wrappers for the three-step ``tseda`` workflow.

This module exposes a stable, developer-friendly surface that mirrors the Dash
UI capabilities while remaining fully scriptable in Python notebooks.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from importlib.resources import as_file, files
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from scipy import stats

from tseda.config.config_loader import ConfigurationManager
from tseda.change_point.change_point_estimator import PELT_ChangePointEstimator
from tseda.evidence_capture import (
    assert_valid_evidence_record,
    build_evidence_record as build_canonical_evidence_record,
    build_failure_evidence_record,
    serialize_evidence_record,
    validate_evidence_record,
    compute_pelt_regime_boundaries,
)
from tseda.decomposition.process_guidance import stochastic_persistence_stop_message
from tseda.decomposition.ssa_decomposition import SSADecomposition
from tseda.decomposition.ssa_result_summary import SSAResultSummary
from tseda.series_stats.sampling_prop import SamplingProp
from tseda.series_stats.summary_statistics import SummaryStatistics
from tseda.segmentation.pelt_segmentation import (
    build_adjusted_analysis_segment,
    get_short_segment_confirmation_message,
    infer_cadence_from_series,
    resolve_minimum_segment_points,
    select_pelt_model,
)
from tseda.user_interface.components.initial_eval_components import (
    create_acf_plot,
    create_box_plot,
    create_kde_plot,
    create_pacf_plot,
    create_scatter_plot,
)


AVAILABLE_BIN_ALGORITHMS = (
    "auto",
    "fd",
    "doane",
    "scott",
    "stone",
    "rice",
    "sturges",
    "sqrt",
)
AVAILABLE_ANALYSIS_MODES = ("full_series", "active_regime")

EXAMPLE_DATASETS: dict[str, str] = {
    "coffee_prices": "data/coffee_prices.csv",
    "monthly_car_sales": "data/monthly-car-sales.csv",
    "trimmed_biomass": "data/trimmed_biomass - generated_biomass_MW_series.csv",
    "white_noise_data": "data/white_noise_data.csv",
    "uci_air_quality_hourly_co": "data/uci_air_quality_hourly_co.csv",
    "ticket_resolution_hourly_nyc311": "data/ticket_resolution_hourly_nyc311.csv",
    "hyndman_arrivals_quarterly_japan": "data/hyndman_arrivals_quarterly_japan.csv",
    "hyndman_goog_daily_close": "data/hyndman_goog_daily_close.csv",
    "hyndman_hyndsight_daily_pageviews": "data/hyndman_hyndsight_daily_pageviews.csv",
    "hyndman_sunspot_monthly_area": "data/hyndman_sunspot_monthly_area.csv",
    "hyndman_usconsumption_quarterly_consumption": "data/hyndman_usconsumption_quarterly_consumption.csv",
}


def _compute_ui_segment_boundaries(
    total_points: int,
    segment_count: int,
    source_series: pd.Series | None = None,
    model: str = "l2",
) -> list[tuple[int, int]]:
    """Mirror the UI boundary selection logic for the selected analysis segment."""
    if total_points <= 0:
        return []

    cap = max(1, int(segment_count))
    cap = min(cap, 5)
    active_series = source_series
    if (
        isinstance(active_series, pd.Series)
        and len(active_series) == total_points
        and total_points > 1
    ):
        try:
            labels = PELT_ChangePointEstimator(
                active_series,
                model=model,
            ).predict_series()
            raw_breaks = [
                index
                for index in range(1, total_points)
                if labels.iloc[index] != labels.iloc[index - 1]
            ]
            if raw_breaks:
                if len(raw_breaks) > cap - 1:
                    step = max(1, len(raw_breaks) // max(1, cap - 1))
                    raw_breaks = sorted(set(raw_breaks[::step] + [raw_breaks[-1]]))
                boundaries = []
                start = 0
                for end in [*raw_breaks, total_points]:
                    boundaries.append((start, int(end)))
                    start = int(end)
                return boundaries
        except (TypeError, ValueError):
            pass
    if cap <= 1:
        return [(0, total_points)]

    boundaries: list[tuple[int, int]] = []
    for idx in range(cap):
        start = idx * (total_points // cap)
        end = total_points if idx == cap - 1 else (idx + 1) * (total_points // cap)
        boundaries.append((start, end))
    return boundaries


def _resolve_ui_analysis_segment(series: pd.Series) -> pd.Series:
    """Return the same final-regime segment the UI analyzes for decomposition."""
    cadence = infer_cadence_from_series(series)
    min_points = resolve_minimum_segment_points(cadence=cadence)
    segment_count = max(1, min(5, len(series) // max(1, min_points)))
    boundaries = _compute_ui_segment_boundaries(len(series), segment_count)
    if not boundaries:
        return series

    last_index = len(boundaries) - 1
    selected_start, selected_end = boundaries[last_index]
    adjustment = build_adjusted_analysis_segment(
        series.to_numpy(),
        segments=boundaries,
        min_points=min_points,
        half_life=float(ConfigurationManager.get("segmentation.final_segment_half_life", 30.0)),
        threshold=float(ConfigurationManager.get("segmentation.final_segment_weight_threshold", 0.95)),
        cadence=cadence,
    )
    if adjustment.get("is_adjusted") and last_index == len(boundaries) - 1:
        selected_start, selected_end = adjustment["selected_segment"]

    return series.iloc[selected_start:selected_end]


def _resolve_analysis_target(
    series: pd.Series,
    *,
    mode: str,
    segment_index: int | None = None,
    pelt_model: str = "l2",
) -> tuple[pd.Series, list[tuple[int, int]], tuple[int, int], dict[str, Any]]:
    """Resolve the series analyzed for an explicit scope selection."""
    if mode not in AVAILABLE_ANALYSIS_MODES:
        raise ValueError(
            f"analysis_mode must be one of {AVAILABLE_ANALYSIS_MODES}."
        )

    cadence = infer_cadence_from_series(series)
    min_points = resolve_minimum_segment_points(cadence=cadence, series=series)
    if mode == "full_series":
        return series, [(0, len(series))], (0, len(series)), {}

    segment_count = max(1, min(5, len(series) // max(1, min_points)))
    boundaries = _compute_ui_segment_boundaries(
        len(series),
        segment_count,
        source_series=series,
        model=pelt_model,
    )
    if not boundaries:
        return series, boundaries, (0, len(series)), {}

    selected_index = len(boundaries) - 1 if segment_index is None else int(segment_index)
    if selected_index < 0:
        selected_index += len(boundaries)
    if selected_index < 0 or selected_index >= len(boundaries):
        raise IndexError(
            f"segment_index {segment_index} is outside the detected "
            f"{len(boundaries)}-segment range."
        )

    selected_bounds = boundaries[selected_index]
    adjustment = build_adjusted_analysis_segment(
        series.to_numpy(),
        segments=boundaries,
        min_points=min_points,
        half_life=float(
            ConfigurationManager.get(
                "segmentation.final_segment_half_life", 30.0
            )
        ),
        threshold=float(
            ConfigurationManager.get(
                "segmentation.final_segment_weight_threshold", 0.95
            )
        ),
        cadence=cadence,
    )
    if adjustment.get("is_adjusted") and selected_index == len(boundaries) - 1:
        selected_bounds = tuple(map(int, adjustment["selected_segment"]))

    return (
        series.iloc[selected_bounds[0] : selected_bounds[1]],
        boundaries,
        selected_bounds,
        adjustment,
    )


@dataclass(slots=True)
class SuitabilityResult:
    """Result object for the SSA dataset suitability check.

    Attributes:
        top_k_ratio: Fraction of total variance explained by the top-k
            eigenvectors.
        top_k: Effective number of eigenvectors used in the ratio.
        threshold: Minimum required explained-variance threshold.
        is_suitable: ``True`` when ``top_k_ratio >= threshold``.
    """

    top_k_ratio: float
    top_k: int
    threshold: float
    is_suitable: bool
    status: str = "suitable"
    reason: str | None = None
    process_class: str | None = None


@dataclass(slots=True)
class GroupingAutoTuneResult:
    """Result payload from automatic window reassignment for DW gating.

    Attributes:
        grouping: Final grouping assignment applied to reconstruction.
        dw_in_range: Whether final Durbin-Watson value is in configured range.
        durbin_watson: Final Durbin-Watson statistic, if available.
        initial_window: Window before auto-tuning.
        final_window: Final window after auto-tuning.
        windows_tried: Ordered list of windows evaluated.
        suitability_passed: Whether suitability gate passed at final window.
        reason: Machine-readable terminal status.
    """

    grouping: dict[str, list[int]]
    dw_in_range: bool
    durbin_watson: float | None
    initial_window: int
    final_window: int
    windows_tried: list[int]
    suitability_passed: bool
    reason: str


def _get_column(frame: pd.DataFrame, col: int | str) -> pd.Series:
    """Resolve a column reference by position or label."""
    if isinstance(col, int):
        if col < 0 or col >= frame.shape[1]:
            raise IndexError(f"Column position {col} is out of range for frame with {frame.shape[1]} columns.")
        return frame.iloc[:, col]
    return frame[col]


def _as_datetime_numeric_series(
    frame: pd.DataFrame,
    timestamp_col: int | str = 0,
    value_col: int | str = 1,
) -> pd.Series:
    """Convert a two-column frame into a clean timestamp-indexed numeric series.

    Args:
        frame: Input data frame containing at least timestamp and value columns.
        timestamp_col: Timestamp column index or name.
        value_col: Numeric value column index or name.

    Returns:
        Timestamp-indexed numeric series sorted by time.

    Raises:
        ValueError: If conversion fails or no numeric values remain.
    """
    timestamp = pd.to_datetime(
        _get_column(frame, timestamp_col),
        errors="coerce",
        format="mixed",
    )
    values = pd.to_numeric(_get_column(frame, value_col), errors="coerce")
    series = pd.Series(values.values, index=timestamp).dropna().sort_index()

    if series.empty:
        raise ValueError("No valid datetime/value rows were found in the provided data.")
    return series


def list_example_datasets() -> list[str]:
    """Return the registry keys for built-in repository example datasets.

    Returns:
        Sorted list of example dataset names that can be passed to
        :func:`load_example_series`.
    """
    return sorted(EXAMPLE_DATASETS.keys())


def load_series_from_csv(
    csv_path: str | Path,
    timestamp_col: int | str = 0,
    value_col: int | str = 1,
    **read_csv_kwargs: Any,
) -> pd.Series:
    """Load a timestamp-indexed numeric series from a CSV file.

    Args:
        csv_path: CSV file path.
        timestamp_col: Timestamp column index or name.
        value_col: Numeric value column index or name.
        **read_csv_kwargs: Extra keyword arguments forwarded to
            :func:`pandas.read_csv`.

    Returns:
        Timestamp-indexed numeric series.

    Raises:
        FileNotFoundError: If the CSV path does not exist.
        ValueError: If no valid datetime/value rows are parsed.
    """
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV path does not exist: {path}")

    frame = pd.read_csv(path, **read_csv_kwargs)
    return _as_datetime_numeric_series(frame, timestamp_col=timestamp_col, value_col=value_col)


def load_example_series(
    dataset_name: str,
    workspace_root: str | Path | None = None,
    timestamp_col: int | str = 0,
    value_col: int | str = 1,
) -> pd.Series:
    """Load one of the repository example datasets as a pandas Series.

    Args:
        dataset_name: Key from :data:`EXAMPLE_DATASETS`.
        workspace_root: Optional workspace root. If omitted, uses current
            working directory.
        timestamp_col: Timestamp column index or name for the source CSV.
        value_col: Value column index or name for the source CSV.

    Returns:
        Timestamp-indexed numeric series for the requested dataset.

    Raises:
        KeyError: If the dataset name is unknown.
        FileNotFoundError: If the resolved CSV path does not exist.
        ValueError: If datetime/value parsing fails.
    """
    if dataset_name not in EXAMPLE_DATASETS:
        valid = ", ".join(list_example_datasets())
        raise KeyError(f"Unknown dataset '{dataset_name}'. Valid names: {valid}")

    relative_path = Path(EXAMPLE_DATASETS[dataset_name])
    root = Path(workspace_root) if workspace_root is not None else Path.cwd()
    csv_path = root / relative_path
    if csv_path.exists():
        return load_series_from_csv(
            csv_path,
            timestamp_col=timestamp_col,
            value_col=value_col,
        )

    packaged_path = files("tseda").joinpath("data", relative_path.name)
    with as_file(packaged_path) as resolved_path:
        return load_series_from_csv(
            resolved_path,
            timestamp_col=timestamp_col,
            value_col=value_col,
        )


def generate_test_dataset_report(output_path: str | Path | None = None) -> Path:
    """Generate benchmark and negative-control evidence for bundled datasets.

    The output mirrors the comprehensive dataset validation used in
    ``tests/test_comprehensive_dataset.py`` and is suitable for documentation or
    manual inspection from the CLI.
    """
    project_root = Path(__file__).resolve().parents[2]
    real_world_dataset_paths = [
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
    ground_truth = {
        "coffee_prices": {"class": "stochastic_persistence"},
        "trimmed_biomass": {"class": "deterministic_trend"},
        "monthly_car_sales": {"class": "periodic", "period": 12.0},
        "uci_air_quality_hourly_co": {"class": "periodic", "period": 24.0},
        "ticket_resolution_hourly_nyc311": {"class": "periodic", "period": 24.0},
        "hyndman_arrivals_quarterly_japan": {"class": "periodic", "period": 4.0},
        "hyndman_goog_daily_close": {"class": "stochastic_persistence"},
        "hyndman_hyndsight_daily_pageviews": {"class": "periodic", "period": 7.0},
        "hyndman_sunspot_monthly_area": {"class": "periodic", "period": 132.0},
        "hyndman_usconsumption_quarterly_consumption": {"class": "stationary_irregular"},
    }
    def _has_component(explained_variance: dict[str, float], component_name: str) -> bool:
        return float(explained_variance.get(component_name, 0.0)) > 0.0

    real_world_rows: list[dict[str, object]] = []
    for dataset_name, relative_path in real_world_dataset_paths:
        series = load_example_series(dataset_name, workspace_root=project_root)
        analysis_series = _resolve_ui_analysis_segment(series)
        api = NotebookThreeStepAPI(series)
        active_api = NotebookThreeStepAPI(analysis_series)
        full_process = api._ensure_ssa().get_process_analysis(scope="full_series")
        active_process = active_api._ensure_ssa().get_process_analysis(scope="active_regime")
        suitability = api.get_suitability_result()
        row: dict[str, object] = {
            "Dataset": dataset_name,
            "Full Process": full_process.process_classification.label,
            "Active Process": active_process.process_classification.label,
            "Full Periods": ", ".join(
                f"{component.period:.2f}"
                for component in full_process.periodic_components
            ),
            "Trend": "\u2014",
            "Seasonality": "\u2014",
            "Persistence": "\u2014",
            "Variance Explained (%)": 0.0,
            "Noise Variance (%)": 0.0,
            "Durbin-Watson": "n/a",
            "Variance Change-Points": "not applicable",
            "Full Suitability": suitability.status,
            "Suitability Reason": suitability.reason or "",
        }

        if not suitability.is_suitable:
            row["Trend"] = "rejected"
            row["Seasonality"] = "rejected"
            real_world_rows.append(row)
            continue

        grouping = api.suggest_grouping_with_window_autotune()
        if not grouping.grouping:
            row["Trend"] = "n/a"
            row["Seasonality"] = "n/a"
            real_world_rows.append(row)
            continue

        reconstructed = api.get_reconstruction_metadata(auto_suggest_if_missing=False)
        explained_variance = reconstructed.get("explained_variance_percent", {})
        if not isinstance(explained_variance, dict):
            explained_variance = {}

        variance_explained = float(
            reconstructed["observation_scale_explained_variance_percent"]
        )
        noise_variance = float(
            reconstructed["observation_scale_unexplained_variance_percent"]
        )
        durbin_watson = reconstructed.get("durbin_watson")

        row["Trend"] = "\u2713" if _has_component(explained_variance, "Trend") else "\u2014"
        row["Seasonality"] = "\u2713" if _has_component(explained_variance, "Seasonality") else "\u2014"
        row["Persistence"] = "\u2713" if _has_component(explained_variance, "Persistence") else "\u2014"
        row["Variance Explained (%)"] = variance_explained
        row["Noise Variance (%)"] = noise_variance
        row["Durbin-Watson"] = float(durbin_watson) if durbin_watson is not None else "n/a"
        variance_change_points = api.get_variance_change_points(
            auto_suggest_if_missing=False
        )
        variance_change_times = api.get_variance_change_point_timestamps(
            auto_suggest_if_missing=False
        )
        if variance_change_times:
            first_time = variance_change_times[0]
            last_time = variance_change_times[-1]
            row["Variance Change-Points"] = (
                f"{len(variance_change_times)} ({first_time} \u2192 {last_time})"
                if len(variance_change_times) > 1
                else f"1 ({first_time})"
            )
        else:
            row["Variance Change-Points"] = "none"
        row["Variance Change-Point Indices"] = ", ".join(
            str(value) for value in variance_change_points
        )
        real_world_rows.append(row)

    output_file = Path(output_path) if output_path is not None else project_root / "data" / "comprehensive_test" / "comprehensive_dataset_results.md"
    output_file.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Test dataset report",
        "",
        "This report exercises the comprehensive dataset validation workflow implemented in `tests/test_comprehensive_dataset.py`.",
        "The observational benchmark contains exactly 10 real-world series.",
        "",
        "## How to run",
        "",
        "```bash",
        "PYTHONPATH=src python -m tseda --generate-test-dataset-report --report-output documents/test_datasets_report.md",
        "# or, when installed as a console script",
        "tseda --generate-test-dataset-report --report-output documents/test_datasets_report.md",
        "```",
        "",
        "The command generates a Markdown summary and exits without starting the Dash UI.",
        "",
        "## Scope and suitability terminology",
        "",
        "**Full Process** classifies behavior over the complete loaded series. "
        "**Active Process** classifies only the selected final/current regime, "
        "using the shared PELT/chunk boundary rules and the half-life lookback "
        "when that final regime is too short. Active Process may therefore be "
        "`indeterminate` even when the full series has a confirmed pattern: the "
        "local segment may not contain enough complete cycles.",
        "",
        "`indeterminate` means the package could not separate valid competing "
        "interpretations with the available scope, cadence, cycle count, or "
        "diagnostics. It is not evidence of no structure. `unsuitable` means the "
        "evidence does not support a deterministic SSA decomposition; diffuse "
        "noise is the canonical example. Stochastic persistence can still be "
        "classified reliably without being suitable for deterministic "
        "Trend/Seasonality extraction.",
        "",
        "**Pareidolia guardrail.** " + stochastic_persistence_stop_message(),
        "",
        "## Dataset summary: 10 real-world series",
        "",
        "Variance columns are observation-scale reconstruction $R^2$ and "
        "unexplained residual variance on the full SSA-preprocessed series. "
        "Per-group spectral shares remain available separately in reconstruction metadata.",
        "",
        "| Dataset | Full Process | Active Process | Full Periods | Variance Change-Points | Trend | Seasonality | Persistence | Variance Explained (%) | Noise Variance (%) | Durbin-Watson |",
        "|---|---|---|---|---|---|---|---|---:|---:|---:|",
    ]

    for row in real_world_rows:
        dw_value = row["Durbin-Watson"]
        formatted_dw = f"{float(dw_value):.2f}" if dw_value != "n/a" and dw_value is not None else "n/a"
        lines.append(
            "| {dataset} | {full_process} | {active_process} | {periods} | {variance_changes} | {trend} | {seasonality} | {persistence} | {variance:.2f} | {noise:.2f} | {dw} |".format(
                dataset=row["Dataset"],
                full_process=row["Full Process"],
                active_process=row["Active Process"],
                periods=row["Full Periods"] or "\u2014",
                variance_changes=row["Variance Change-Points"],
                trend=row["Trend"],
                seasonality=row["Seasonality"],
                persistence=row["Persistence"],
                variance=float(row["Variance Explained (%)"]),
                noise=float(row["Noise Variance (%)"]),
                dw=formatted_dw,
            )
        )

    lines.extend([
        "",
        "## Ground-truth due diligence",
        "",
        "The expected process classes and periods below come from "
        "[`test_case_ground_truth.md`](test_case_ground_truth.md), not "
        "from the package output. The observed columns are produced independently "
        "by the process-aware SSA pipeline. A period matches when the package "
        "estimate is within 15% of the expected value.",
        "",
        "| Dataset | Expected Process | Produced Process | Expected Period | Produced Period | Comparison |",
        "|---|---|---|---:|---:|---|",
    ])

    for row in real_world_rows:
        dataset = str(row["Dataset"])
        expected = ground_truth[dataset]
        expected_class = str(expected["class"])
        produced_class = str(row["Full Process"])
        expected_period = expected.get("period")
        observed_periods = [
            float(value.strip())
            for value in str(row["Full Periods"]).split(",")
            if value.strip() and value.strip() != "\u2014"
        ]
        matched_period = None
        if expected_period is not None:
            matches = [
                period
                for period in observed_periods
                if abs(period - float(expected_period)) / float(expected_period) <= 0.15
            ]
            matched_period = min(matches, key=lambda period: abs(period - float(expected_period))) if matches else None
            period_match = matched_period is not None
        else:
            period_match = True
        class_match = produced_class == expected_class
        verdict = "Matches" if class_match and period_match else "Review"
        expected_period_text = f"{float(expected_period):.2f}" if expected_period is not None else "\u2014"
        produced_period_text = (
            f"{matched_period:.2f}"
            if matched_period is not None
            else (", ".join(f"{period:.2f}" for period in observed_periods) if observed_periods else "\u2014")
        )
        lines.append(
            f"| {dataset} | {expected_class} | {produced_class} | "
            f"{expected_period_text} | {produced_period_text} | {verdict} |"
        )

    lines.extend([
        "",
        "## Indeterminate and unsuitable cases in this run",
        "",
        "| Dataset | Full Process | Active Process | Full Suitability | Interpretation |",
        "|---|---|---|---|---|",
    ])
    for row in real_world_rows:
        active_class = str(row["Active Process"])
        suitability_status = str(row["Full Suitability"])
        interpretation: list[str] = []
        if active_class == "indeterminate":
            interpretation.append(
                "The active regime is underpowered or contradictory; retain the full-series result."
            )
        if suitability_status == "unsuitable":
            if str(row["Full Process"]) == "stochastic_persistence":
                interpretation.append(stochastic_persistence_stop_message())
            else:
                interpretation.append(
                    str(row["Suitability Reason"])
                    or "Deterministic SSA reconstruction is unsupported."
                )
        if suitability_status == "indeterminate":
            interpretation.append(
                str(row["Suitability Reason"]) or "Suitability could not be determined."
            )
        if interpretation:
            lines.append(
                f"| {row['Dataset']} | {row['Full Process']} | {active_class} | "
                f"{suitability_status} | {' '.join(interpretation)} |"
            )
    if not any(
        str(row["Active Process"]) == "indeterminate"
        or str(row["Full Suitability"]) in {"unsuitable", "indeterminate"}
        for row in real_world_rows
    ):
        lines.append("| \u2014 | \u2014 | \u2014 | \u2014 | No indeterminate or unsuitable cases in this run. |")

    output_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_file


class NotebookThreeStepAPI:
    """Notebook-first wrapper exposing the same three-step workflow as the UI.

    The class keeps decomposition state (window, SSA model, grouping) so each
    feature can be called independently in notebooks while preserving continuity
    across steps.
    """

    def __init__(
        self,
        series: pd.Series,
        window: int | None = None,
        apply_window_refinement: bool = True,
        analysis_mode: str = "full_series",
        segment_index: int | None = None,
        pelt_model: str = "l2",
    ) -> None:
        """Create a notebook workflow session for one time series.

        Args:
            series: Timestamp-indexed numeric input series.
            window: Optional initial SSA window. If omitted, the cadence-based
                heuristic from :class:`tseda.series_stats.sampling_prop.SamplingProp`
                is used.
            apply_window_refinement: Whether to apply the same eigen-tail
                refinement loop used by the UI.
            analysis_mode: ``"full_series"`` analyzes all observations, while
                ``"active_regime"`` runs PELT segmentation and analyzes one
                detected regime (the final regime by default).
            segment_index: Regime to use in ``"active_regime"`` mode.
            pelt_model: Cost model identifier retained with segmentation
                metadata. PELT currently supports ``"l2"`` and ``"rbf"``.

        Raises:
            ValueError: If a valid default window cannot be inferred.
        """
        ConfigurationManager.load_config()
        self._input_series = self._validate_series(series)
        self._full_series = self._input_series.copy()
        (
            self._series,
            self._segment_boundaries,
            self._selected_boundaries,
            self._segment_adjustment,
        ) = _resolve_analysis_target(
            self._full_series,
            mode=analysis_mode,
            segment_index=segment_index,
            pelt_model=pelt_model,
        )
        self._analysis_mode = analysis_mode
        self._segment_index = segment_index
        self._pelt_model = pelt_model
        self._sampling = SamplingProp(self._series)

        inferred_window = self._sampling._freq_window
        if window is None:
            if inferred_window is None or int(inferred_window) <= 0:
                raise ValueError(
                    "Could not infer a valid window from sampling frequency; pass an explicit window."
                )
            window = int(inferred_window)

        self._window = int(window)
        self._ssa: SSADecomposition | None = None
        self._grouping: dict[str, list[int]] | None = None
        self._summary: SSAResultSummary | None = None
        self._window_history: list[int] = []
        self._manual_configuration_overrides: list[dict[str, Any]] = []
        self._build_decomposition(self._window, apply_window_refinement=apply_window_refinement)

    @staticmethod
    def _validate_series(series: pd.Series) -> pd.Series:
        """Return a cleaned datetime-indexed numeric series.

        Args:
            series: Input series.

        Returns:
            Sorted numeric series with datetime index and dropped missing rows.

        Raises:
            ValueError: If the result is empty after validation.
        """
        values = pd.to_numeric(series, errors="coerce")
        index = pd.to_datetime(series.index, errors="coerce")
        cleaned = pd.Series(
            values.values,
            index=index,
            name=series.name,
        ).dropna().sort_index()
        if cleaned.empty:
            raise ValueError("Series must contain at least one valid datetime/value observation.")
        return cleaned

    @property
    def series(self) -> pd.Series:
        """Return the validated series currently targeted for analysis."""
        return self._series.copy()

    @property
    def full_series(self) -> pd.Series:
        """Return the complete validated source series."""
        return self._full_series.copy()

    def get_analysis_mode(self) -> str:
        """Return the active analysis scope."""
        return self._analysis_mode

    def get_analysis_boundaries(self) -> tuple[list[tuple[int, int]], tuple[int, int]]:
        """Return detected regime boundaries and effective selected bounds."""
        return list(self._segment_boundaries), tuple(self._selected_boundaries)

    def set_analysis_mode(
        self,
        analysis_mode: str,
        segment_index: int | None = None,
        *,
        apply_window_refinement: bool = True,
    ) -> str:
        """Switch between full-series and PELT active-regime analysis."""
        (
            active_series,
            boundaries,
            selected_boundaries,
            adjustment,
        ) = _resolve_analysis_target(
            self._full_series,
            mode=analysis_mode,
            segment_index=segment_index,
            pelt_model=self._pelt_model,
        )
        self._series = active_series
        self._segment_boundaries = boundaries
        self._selected_boundaries = selected_boundaries
        self._segment_adjustment = adjustment
        self._analysis_mode = analysis_mode
        self._segment_index = segment_index
        self._sampling = SamplingProp(self._series)
        inferred_window = self._sampling._freq_window
        if inferred_window is None or int(inferred_window) <= 0:
            inferred_window = self._window
        self._window_history = []
        self._build_decomposition(
            min(int(inferred_window), max(1, len(self._series) // 2)),
            apply_window_refinement=apply_window_refinement,
        )
        return self._analysis_mode

    def get_configuration(self) -> dict[str, Any]:
        """Return the effective full configuration dictionary.

        Returns:
            Deep copy of the currently loaded ``tseda_config.yaml`` content.
        """
        return deepcopy(ConfigurationManager.load_config())

    @staticmethod
    def validate_evidence_record(record: Mapping[str, Any]) -> list[str]:
        """Return all validation errors for a canonical KMDS evidence record."""
        return validate_evidence_record(record)

    @staticmethod
    def build_failure_evidence_record(
        error: BaseException | str,
        *,
        code: str = "analysis_failed",
        stage: str = "validation",
        entry_point: str = "programmatic",
        analyst_note: str | None = None,
        input_metadata: Mapping[str, Any] | None = None,
        validation: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a canonical failure record without requiring a valid analysis."""
        return build_failure_evidence_record(
            error=error,
            code=code,
            stage=stage,
            entry_point=entry_point,
            analyst_note=analyst_note,
            input_metadata=input_metadata,
            validation=validation
            or {
                "status": "invalid",
                "checks": [
                    {
                        "name": stage,
                        "result": "fail",
                        "failure_code": code,
                        "corrective_action": "Correct the reported problem and rerun the analysis.",
                        "continued": False,
                        "count": None,
                    }
                ],
                "analysis_continued": False,
            },
        )

    def build_evidence_record(
        self,
        *,
        analyst_note: str | None = None,
        analysis_purpose: str | None = None,
        downstream_use: Sequence[str] | str | None = None,
        dataset_name: str | None = None,
        data_source: str | None = None,
        input_file_name: str | None = None,
        full_series: pd.Series | None = None,
        entry_point: str = "notebook_api",
        raw_boundaries: Sequence[tuple[int, int]] | None = None,
        selected_boundaries: tuple[int, int] | None = None,
        segment_adjustment: Mapping[str, Any] | None = None,
        selected_pelt_model: str | None = None,
        pelt_model_source: str = "automatic",
        adjusted_final_regime_accepted: bool | None = None,
        run_monte_carlo: bool = False,
        additional_errors: Sequence[Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Build the canonical KMDS record without mutating a knowledge base."""
        full_series = (
            self._validate_series(full_series)
            if full_series is not None
            else self._full_series
        )
        uses_session_scope = full_series.equals(self._full_series)
        advisor_model = (
            self.get_segment_model_advice(full_series)
            if self._analysis_mode == "active_regime"
            else None
        )
        boundaries = list(
            raw_boundaries
            or (
                self._segment_boundaries
                if uses_session_scope
                else compute_pelt_regime_boundaries(full_series)
            )
        )
        if segment_adjustment is None:
            segment_adjustment = (
                self._segment_adjustment
                if uses_session_scope
                else build_adjusted_analysis_segment(
                    full_series,
                    segments=boundaries,
                    min_points=resolve_minimum_segment_points(
                        cadence=infer_cadence_from_series(full_series),
                        series=full_series,
                    ),
                    half_life=float(ConfigurationManager.get("segmentation.final_segment_half_life", 30.0)),
                    threshold=float(ConfigurationManager.get("segmentation.final_segment_weight_threshold", 0.95)),
                    cadence=infer_cadence_from_series(full_series),
                )
            )
        if selected_boundaries is None:
            active_locations = full_series.index.get_indexer(self._series.index)
            if uses_session_scope:
                selected_boundaries = tuple(self._selected_boundaries)
            elif (
                np.all(active_locations >= 0)
                and len(active_locations)
                and len(active_locations) < len(full_series)
            ):
                selected_boundaries = (
                    int(active_locations.min()),
                    int(active_locations.max()) + 1,
                )
            else:
                adjusted_boundaries = segment_adjustment.get("selected_segment")
                selected_boundaries = (
                    tuple(map(int, adjusted_boundaries))
                    if adjusted_boundaries
                    else tuple(boundaries[-1])
                )
        active_series = full_series.iloc[
            selected_boundaries[0] : selected_boundaries[1]
        ]
        if self._series.equals(active_series):
            active_api = self
            active_ssa = self._ensure_ssa()
            active_grouping = self._grouping
            active_window_history = self._window_history
        else:
            active_api = NotebookThreeStepAPI(
                active_series,
                window=self.get_window(),
                apply_window_refinement=False,
            )
            active_ssa = active_api._ensure_ssa()
            active_grouping = None
            active_window_history = active_api._window_history
        active_process = active_ssa.get_process_analysis(
            scope="active_regime",
            run_monte_carlo=run_monte_carlo,
        ).to_dict()
        full_api = NotebookThreeStepAPI(
            full_series,
            apply_window_refinement=False,
        )
        full_process = full_api._ensure_ssa().get_process_analysis(
            scope="full_series",
            run_monte_carlo=run_monte_carlo,
        ).to_dict()
        if self._analysis_mode == "full_series":
            active_process = full_process
        record = build_canonical_evidence_record(
            active_series,
            full_series=full_series,
            input_series=full_series,
            process_assessment={
                "full_series": full_process,
                "active_regime": active_process,
            },
            ssa_object=active_ssa,
            grouping=active_grouping,
            window_history=active_window_history,
            raw_boundaries=boundaries,
            selected_boundaries=selected_boundaries,
            segment_adjustment=segment_adjustment,
            advisor_model=advisor_model,
            selected_model=(
                selected_pelt_model or advisor_model
                if self._analysis_mode == "active_regime"
                else None
            ),
            model_selection_source=(
                pelt_model_source
                if self._analysis_mode == "active_regime"
                else "not_applicable_full_series"
            ),
            entry_point=entry_point,
            dataset_name=dataset_name,
            data_source=data_source,
            input_file_name=input_file_name,
            generated_narrative=SSAResultSummary(
                active_ssa,
                active_series,
                int(getattr(active_ssa, "_window", self.get_window())),
            ).build_observation_text(),
            analyst_note=analyst_note,
            manual_configuration_overrides=self._manual_configuration_overrides,
            adjusted_final_regime_accepted=adjusted_final_regime_accepted,
            selected_analysis_scope=self._analysis_mode,
            analysis_purpose=analysis_purpose,
            downstream_use=downstream_use,
            additional_errors=additional_errors,
        )
        return record

    def serialize_evidence_record(self, record: Mapping[str, Any]) -> str:
        """Serialize an evidence record in canonical compact JSON form."""
        assert_valid_evidence_record(record)
        return serialize_evidence_record(record)

    def save_evidence_record(
        self,
        destination: str | Path,
        *,
        record: Mapping[str, Any] | None = None,
        **capture_context: Any,
    ) -> dict[str, str]:
        """Build (when needed), validate, and save an evidence record to KMDS."""
        from tseda.data_writers.kmds_writer import save_evidence_record

        payload = dict(record) if record is not None else self.build_evidence_record(**capture_context)
        return save_evidence_record(payload, destination)

    def save_kmds_record(
        self,
        destination: str | Path,
        **capture_context: Any,
    ) -> dict[str, str]:
        """Compatibility alias for saving a canonical record to KMDS."""
        return self.save_evidence_record(destination, **capture_context)

    def get_grouping_heuristic_configuration(self) -> dict[str, Any]:
        """Return grouping heuristic configuration used for SSA auto-grouping.

        Returns:
            Deep copy of ``grouping_heuristic`` configuration section.
        """
        return deepcopy(ConfigurationManager.get_section("grouping_heuristic"))

    def get_sampling_properties(self) -> pd.DataFrame:
        """Return sampling properties used in Step 1.

        Returns:
            DataFrame with property/value rows.
        """
        return self._sampling.view_properties()

    def get_summary_statistics(self) -> pd.DataFrame:
        """Return descriptive summary statistics for the current series.

        Returns:
            DataFrame containing mean, variance, percentiles, skewness, and kurtosis.
        """
        return SummaryStatistics(self._series).compute_statistics()

    def _resolve_bin_count(
        self,
        bin_count: int | None,
        bin_algorithm: str,
    ) -> int | None:
        """Resolve histogram bin count from explicit value or named algorithm.

        Args:
            bin_count: Explicit number of bins. If provided and positive, it is
                used as-is.
            bin_algorithm: Algorithm name accepted by
                :func:`numpy.histogram_bin_edges` (for example ``"scott"``,
                ``"fd"``, ``"sturges"``, ``"auto"``).

        Returns:
            Positive integer bin count or ``None`` when auto sizing should be used.

        Raises:
            ValueError: If bin_count is non-positive or algorithm is invalid.
        """
        if bin_count is not None:
            if int(bin_count) <= 0:
                raise ValueError("bin_count must be a positive integer when provided.")
            return int(bin_count)

        values = self._series.dropna().values.astype(float)
        if values.size < 2:
            return 1

        algo = str(bin_algorithm).strip().lower()
        if algo not in AVAILABLE_BIN_ALGORITHMS:
            raise ValueError(
                f"Unsupported bin_algorithm '{bin_algorithm}'. "
                f"Choose one of: {', '.join(AVAILABLE_BIN_ALGORITHMS)}"
            )

        edges = np.histogram_bin_edges(values, bins=algo)
        return max(len(edges) - 1, 1)

    def get_kde_plot(
        self,
        show_kde: bool = True,
        bin_count: int | None = None,
        bin_algorithm: str = "fd",
    ) -> go.Figure:
        """Get the Step-1 distribution plot (histogram and optional KDE).

        Args:
            show_kde: Whether to overlay the KDE curve.
            bin_count: Explicit histogram bin count.
            bin_algorithm: Bin selection rule used when ``bin_count`` is omitted;
                supports numpy rules such as ``"scott"``, ``"fd"``, and
                ``"sturges"``.

        Returns:
            Plotly figure with histogram and optional KDE curve.
        """
        resolved_bin_count = self._resolve_bin_count(bin_count=bin_count, bin_algorithm=bin_algorithm)
        return create_kde_plot(self._series, show_kde=show_kde, bin_count=resolved_bin_count)

    def get_box_plot(self) -> go.Figure:
        """Get the Step-1 box plot for value spread diagnostics.

        Returns:
            Plotly box plot figure.
        """
        return create_box_plot(self._series)

    def get_scatter_plot(self) -> go.Figure:
        """Get the Step-1 scatter/line plot with trend overlay.

        Returns:
            Plotly time-series scatter figure.
        """
        show_segmentation = self._analysis_mode == "active_regime"
        return create_scatter_plot(
            self._full_series,
            show_segmentation=show_segmentation,
            segment_boundaries=self._segment_boundaries if show_segmentation else None,
        )

    def get_acf_plot(self, lags: int = 40) -> go.Figure:
        """Get the Step-1 autocorrelation plot.

        Args:
            lags: Maximum lag count.

        Returns:
            Plotly ACF figure.
        """
        return create_acf_plot(self._series, lags=lags)

    def get_pacf_plot(self, lags: int = 40, method: str = "yw") -> go.Figure:
        """Get the Step-1 partial autocorrelation plot.

        Args:
            lags: Maximum lag count.
            method: PACF estimator method forwarded to statsmodels.

        Returns:
            Plotly PACF figure.
        """
        return create_pacf_plot(self._series, lags=lags, method=method)

    def get_segment_model_advice(
        self,
        signal: pd.Series | np.ndarray | None = None,
        component_type: str = "trend",
    ) -> str:
        """Return the programmatic recommendation for the PELT cost model."""
        source = self._series if signal is None else signal
        return select_pelt_model(np.asarray(source, dtype=float), component_type=component_type)

    def get_short_segment_alert(
        self,
        cadence: str | None = None,
        required_points: int | None = None,
        final_length: int = 0,
    ) -> str:
        """Return the explicit user-facing message for a short final segment."""
        resolved_cadence = cadence or self._sampling._freq_name or "weekly"
        min_points = required_points if required_points is not None else resolve_minimum_segment_points(cadence=resolved_cadence)
        return get_short_segment_confirmation_message(
            cadence=resolved_cadence,
            required_points=min_points,
            final_len=final_length,
        )

    def adjust_final_segment_for_analysis(
        self,
        segments: Sequence[tuple[int, int]] | Sequence[list[int]],
        min_points: int | None = None,
        half_life: float = 30.0,
        threshold: float = 0.95,
        cadence: str | None = None,
    ) -> dict[str, object]:
        """Compute a statistically stable final-analysis segment if the last one is too short."""
        resolved_cadence = cadence or (self._sampling._freq_name if hasattr(self._sampling, "_freq_name") else None)
        return build_adjusted_analysis_segment(
            self._series.to_numpy(),
            segments=segments,
            min_points=min_points,
            half_life=half_life,
            threshold=threshold,
            cadence=resolved_cadence,
        )

    def _build_decomposition(self, window: int, apply_window_refinement: bool) -> None:
        """Build or rebuild the SSA decomposition state.

        Args:
            window: Requested SSA window.
            apply_window_refinement: Whether to run the same tail-spread
                refinement loop as the UI.
        """
        selected_window = int(window)
        ssa = SSADecomposition(self._series, selected_window)

        if apply_window_refinement:
            min_tail_spread = float(ConfigurationManager.get("window_refinement.min_tail_spread", 0.10))
            eigenvalues = np.asarray(getattr(ssa, "_eigenvalues", []), dtype=float)
            total = float(np.sum(eigenvalues))
            while (
                eigenvalues.size > 0
                and total > 0.0
                and float(eigenvalues[-1]) / total >= min_tail_spread
                and selected_window * 2 <= len(self._series) // 2
            ):
                selected_window *= 2
                ssa = SSADecomposition(self._series, selected_window)
                eigenvalues = np.asarray(getattr(ssa, "_eigenvalues", []), dtype=float)
                total = float(np.sum(eigenvalues))

        self._window = selected_window
        self._ssa = ssa
        self._grouping = None
        self._summary = None
        self._window_history.append(selected_window)

    def get_window(self) -> int:
        """Get the current SSA window size used by the decomposition.

        Returns:
            Current window size.
        """
        return int(self._window)

    def set_window(self, window: int, apply_window_refinement: bool = False) -> int:
        """Set and rebuild the SSA window.

        Args:
            window: New SSA window size.
            apply_window_refinement: Whether to apply refinement loop after setting.

        Returns:
            Effective window after optional refinement.

        Raises:
            ValueError: If window is not positive.
        """
        if int(window) <= 0:
            raise ValueError("window must be a positive integer.")
        self._manual_configuration_overrides.append(
            {"setting": "ssa_window", "value": int(window), "source": "analyst"}
        )
        self._build_decomposition(int(window), apply_window_refinement=apply_window_refinement)
        return self.get_window()

    def _ensure_ssa(self) -> SSADecomposition:
        """Return active SSA decomposition object.

        Returns:
            Current SSA decomposition.
        """
        if self._ssa is None:
            self._build_decomposition(self._window, apply_window_refinement=False)
        return self._ssa

    def get_suitability_result(
        self,
        top_k_eigenvectors: int | None = None,
        min_explained_variance: float | None = None,
    ) -> SuitabilityResult:
        """Evaluate the same top-k eigenvalue suitability gate used by the UI.

        Args:
            top_k_eigenvectors: Number of leading eigenvalues to sum. If omitted,
                uses ``suitability_check.top_k_eigenvectors`` from config.
            min_explained_variance: Minimum required variance concentration ratio.
                If omitted, uses ``suitability_check.min_explained_variance``.

        Returns:
            SuitabilityResult with pass/fail and computed ratios.
        """
        ssa = self._ensure_ssa()
        eigenvalues = np.asarray(getattr(ssa, "_eigenvalues", []), dtype=float)

        top_k = int(
            top_k_eigenvectors
            if top_k_eigenvectors is not None
            else ConfigurationManager.get("suitability_check.top_k_eigenvectors", 5)
        )
        threshold = float(
            min_explained_variance
            if min_explained_variance is not None
            else ConfigurationManager.get("suitability_check.min_explained_variance", 0.40)
        )

        total = float(np.sum(eigenvalues)) if eigenvalues.size > 0 else 0.0
        k = min(max(top_k, 1), eigenvalues.size if eigenvalues.size > 0 else 1)
        ratio = (float(np.sum(eigenvalues[:k])) / total) if total > 0.0 else 0.0

        process_analysis = ssa.get_process_analysis()
        legacy_suitable = ratio >= threshold
        process_suitable = process_analysis.decomposition_suitability.status == "suitable"
        status = process_analysis.decomposition_suitability.status
        has_explicit_legacy_override = (
            top_k_eigenvectors is not None or min_explained_variance is not None
        )
        if has_explicit_legacy_override:
            is_suitable = legacy_suitable
            status = "suitable" if legacy_suitable else "unsuitable"
        elif legacy_suitable and status == "suitable":
            is_suitable = True
        elif legacy_suitable and status == "indeterminate":
            is_suitable = False
        else:
            is_suitable = legacy_suitable and process_suitable

        return SuitabilityResult(
            is_suitable=is_suitable,
            top_k=k,
            top_k_ratio=ratio,
            threshold=threshold,
            status=status,
            reason=process_analysis.decomposition_suitability.reason,
            process_class=process_analysis.process_classification.label,
        )

    def get_process_analysis(
        self,
        scope: str = "active_regime",
        run_monte_carlo: bool = False,
    ) -> dict[str, Any]:
        """Return the process-aware classification for the current scope."""
        if scope not in {"active_regime", "full_series"}:
            raise ValueError("scope must be 'active_regime' or 'full_series'.")
        return self._ensure_ssa().get_process_analysis(
            scope=scope,
            run_monte_carlo=run_monte_carlo,
        ).to_dict()

    def get_process_analyses_by_scope(self) -> dict[str, dict[str, Any]]:
        """Return full-series and reproducible default active-regime analyses."""
        active_series = _resolve_analysis_target(
            self._full_series,
            mode="active_regime",
        )[0]
        active_api = NotebookThreeStepAPI(
            active_series,
            apply_window_refinement=True,
        )
        full_result = self._ensure_ssa().get_process_analysis(scope="full_series")
        active_result = active_api._ensure_ssa().get_process_analysis(scope="active_regime")
        return {
            "full_series": full_result.to_dict(),
            "active_regime": active_result.to_dict(),
        }

    def get_eigen_plot(self) -> go.Figure:
        """Get Step-2 eigenvalue explained-variance plot.

        Returns:
            Plotly eigenvalue variance figure.
        """
        return self._ensure_ssa().eigenplot()

    def get_eigen_vector_plot(self) -> Any:
        """Get Step-2 SSA eigenvector plot.

        Returns:
            Matplotlib figure generated by ``ssalib``.
        """
        return self._ensure_ssa().eigen_vector_plot()

    def get_wcorr_plot(self) -> Any:
        """Get Step-2 weighted-correlation matrix plot.

        Returns:
            Matplotlib figure with the SSA w-correlation matrix.
        """
        return self._ensure_ssa().wcorr_plot()

    def suggest_grouping(
        self,
        grouping_config: Mapping[str, int | float | str] | None = None,
    ) -> tuple[dict[str, list[int]], bool]:
        """Run automatic grouping heuristic and apply the suggested grouping.

        Args:
            grouping_config: Optional per-call overrides for
                ``grouping_heuristic`` settings (for example
                ``pool_selection_method``, ``kneedle_min_distance``, and
                ``pair_similarity_tolerance``).

        Returns:
            A tuple of ``(grouping, durbin_watson_in_range)`` where grouping has
            ``Trend``, ``Seasonality``, and ``Noise`` keys.
        """
        ssa = self._ensure_ssa()
        process_analysis = ssa.get_process_analysis()
        if (
            process_analysis.decomposition_suitability.status == "unsuitable"
        ):
            if process_analysis.process_classification.label == "stochastic_persistence":
                raise ValueError(stochastic_persistence_stop_message())
            raise ValueError(
                "This scope is unsuitable for deterministic SSA decomposition: "
                f"{process_analysis.decomposition_suitability.reason}."
            )
        grouping_payload = dict(grouping_config) if grouping_config is not None else None
        if grouping_payload is not None:
            self._manual_configuration_overrides.extend(
                {
                    "setting": f"grouping_heuristic.{key}",
                    "value": value,
                    "source": "analyst",
                }
                for key, value in grouping_payload.items()
            )
        grouping, dw_satisfied = ssa.suggest_reconstruction_groups(grouping_config=grouping_payload)
        self._grouping = {k: list(v) for k, v in grouping.items()}
        self._summary = None
        return self.get_grouping(), bool(dw_satisfied)

    def suggest_grouping_with_window_autotune(
        self,
        grouping_config: Mapping[str, int | float | str] | None = None,
        max_window: int | None = None,
        doubling_factor: int = 2,
    ) -> GroupingAutoTuneResult:
        """Auto-suggest grouping and reassign window until DW gate is met.

        The method mirrors UI behavior used during manual retries: run grouping,
        evaluate DW, and when not in range, increase window size and retry until
        either DW is satisfied or the max window limit is reached.

        Args:
            grouping_config: Optional overrides for ``grouping_heuristic``.
            max_window: Upper bound for reassignment; defaults to ``len(series)//2``.
            doubling_factor: Multiplier for each reassignment step.

        Returns:
            GroupingAutoTuneResult with final grouping, DW status, and diagnostics.

        Raises:
            ValueError: If doubling_factor is less than 2.
        """
        if int(doubling_factor) < 2:
            raise ValueError("doubling_factor must be >= 2.")

        ssa = self._ensure_ssa()
        initial_window = int(self.get_window())
        current_window = initial_window
        upper_bound = int(max_window) if max_window is not None else len(self._series) // 2
        upper_bound = max(1, upper_bound)

        windows_tried: list[int] = [current_window]
        process_analysis = ssa.get_process_analysis()
        preferred_windows = sorted(
            {
                int(component.window)
                for component in process_analysis.periodic_components
                if 2 <= int(component.window) <= upper_bound
            }
        )
        if preferred_windows and current_window not in preferred_windows:
            compatible_windows = [
                candidate
                for candidate in preferred_windows
                if current_window >= candidate and current_window % candidate == 0
            ]
            if not compatible_windows:
                preferred_window = min(
                    preferred_windows,
                    key=lambda candidate: abs(candidate - current_window),
                )
                current_window = self.set_window(
                    preferred_window,
                    apply_window_refinement=False,
                )
                ssa = self._ensure_ssa()
                windows_tried.append(current_window)
        grouping_payload = dict(grouping_config) if grouping_config is not None else None

        suitability = self.get_suitability_result()
        if not suitability.is_suitable:
            return GroupingAutoTuneResult(
                grouping={},
                dw_in_range=False,
                durbin_watson=None,
                initial_window=initial_window,
                final_window=current_window,
                windows_tried=windows_tried,
                suitability_passed=False,
                reason="suitability_failed",
            )

        grouping, dw_ok = self.suggest_grouping(grouping_config=grouping_payload)
        self.set_grouping(grouping=grouping)
        metadata = self.get_reconstruction_metadata(auto_suggest_if_missing=False)
        dw_value = metadata.get("durbin_watson")
        process_analysis = ssa.get_process_analysis()
        verified_period_at_current_window = any(
            component.window == current_window
            for component in process_analysis.periodic_components
        )

        if dw_ok:
            return GroupingAutoTuneResult(
                grouping=self.get_grouping(),
                dw_in_range=True,
                durbin_watson=float(dw_value) if dw_value is not None else None,
                initial_window=initial_window,
                final_window=current_window,
                windows_tried=windows_tried,
                suitability_passed=True,
                reason="dw_satisfied",
            )
        if verified_period_at_current_window:
            return GroupingAutoTuneResult(
                grouping=self.get_grouping(),
                dw_in_range=False,
                durbin_watson=float(dw_value) if dw_value is not None else None,
                initial_window=initial_window,
                final_window=current_window,
                windows_tried=windows_tried,
                suitability_passed=True,
                reason="period_verified_dw_outside_target",
            )

        while current_window * int(doubling_factor) <= upper_bound:
            current_window = self.set_window(
                current_window * int(doubling_factor),
                apply_window_refinement=False,
            )
            windows_tried.append(current_window)

            suitability = self.get_suitability_result()
            if not suitability.is_suitable:
                return GroupingAutoTuneResult(
                    grouping={},
                    dw_in_range=False,
                    durbin_watson=None,
                    initial_window=initial_window,
                    final_window=current_window,
                    windows_tried=windows_tried,
                    suitability_passed=False,
                    reason="suitability_failed_after_reassignment",
                )

            grouping, dw_ok = self.suggest_grouping(grouping_config=grouping_payload)
            self.set_grouping(grouping=grouping)
            metadata = self.get_reconstruction_metadata(auto_suggest_if_missing=False)
            dw_value = metadata.get("durbin_watson")

            if dw_ok:
                return GroupingAutoTuneResult(
                    grouping=self.get_grouping(),
                    dw_in_range=True,
                    durbin_watson=float(dw_value) if dw_value is not None else None,
                    initial_window=initial_window,
                    final_window=current_window,
                    windows_tried=windows_tried,
                    suitability_passed=True,
                    reason="dw_satisfied_after_reassignment",
                )

        return GroupingAutoTuneResult(
            grouping=self.get_grouping(),
            dw_in_range=False,
            durbin_watson=float(dw_value) if dw_value is not None else None,
            initial_window=initial_window,
            final_window=current_window,
            windows_tried=windows_tried,
            suitability_passed=True,
            reason="dw_not_satisfied_max_window",
        )

    def get_grouping(self) -> dict[str, list[int]]:
        """Get the active component grouping.

        Returns:
            Grouping dictionary. Empty dict if not set yet.
        """
        if self._grouping is None:
            return {}
        return {k: list(v) for k, v in self._grouping.items()}

    def set_grouping(
        self,
        grouping: Mapping[str, Sequence[int]] | None = None,
        trend: Sequence[int] | None = None,
        seasonality: Sequence[int] | None = None,
        noise: Sequence[int] | None = None,
    ) -> dict[str, list[int]]:
        """Set and apply reconstruction grouping for Step 2.

        You can either pass ``grouping`` directly or use explicit ``trend``,
        ``seasonality``, and ``noise`` sequences.

        Args:
            grouping: Mapping from group name to component indices.
            trend: Component indices for trend.
            seasonality: Component indices for seasonality.
            noise: Component indices for noise.

        Returns:
            Normalized grouping that was applied.

        Raises:
            ValueError: If indices overlap or are out of range.
        """
        ssa = self._ensure_ssa()
        process_analysis = ssa.get_process_analysis()
        if (
            process_analysis.decomposition_suitability.status == "unsuitable"
        ):
            if process_analysis.process_classification.label == "stochastic_persistence":
                raise ValueError(stochastic_persistence_stop_message())
            raise ValueError(
                "This scope is unsuitable for deterministic SSA decomposition: "
                f"{process_analysis.decomposition_suitability.reason}."
            )

        if grouping is None:
            grouping = {
                "Trend": list(trend or []),
                "Seasonality": list(seasonality or []),
                "Noise": list(noise or []),
            }

        normalized: dict[str, list[int]] = {}
        used: set[int] = set()
        max_component = self.get_window() - 1

        for name, indices in grouping.items():
            key = str(name).strip()
            if not key:
                continue
            int_indices = [int(i) for i in indices]
            for idx in int_indices:
                if idx < 0 or idx > max_component:
                    raise ValueError(
                        f"Component index {idx} is out of range [0, {max_component}] for window {self.get_window()}."
                    )
                if idx in used:
                    raise ValueError("Grouping contains overlapping component indices.")
                used.add(idx)
            normalized[key] = int_indices

        if not normalized:
            raise ValueError("At least one non-empty grouping entry is required.")

        ssa.set_reconstruction(normalized)
        self._manual_configuration_overrides.append(
            {
                "setting": "reconstruction_grouping",
                "value": deepcopy(normalized),
                "source": "analyst",
            }
        )
        self._grouping = normalized
        self._summary = None
        return self.get_grouping()

    def _ensure_grouping(self) -> dict[str, list[int]]:
        """Ensure a reconstruction grouping is available and applied."""
        if self._grouping is None:
            grouping, _ = self.suggest_grouping()
            self.set_grouping(grouping=grouping)
        return self._grouping

    def get_reconstruction_plot(
        self,
        auto_suggest_if_missing: bool = True,
        show_variance_change_points: bool = True,
    ) -> go.Figure:
        """Get Step-2 reconstruction plot for currently grouped components.

        Args:
            auto_suggest_if_missing: If True and no grouping exists yet, auto-suggest
                and apply a grouping first.
            show_variance_change_points: Whether to mark residual-variance shifts.

        Returns:
            Plotly reconstruction figure.

        Raises:
            ValueError: If no grouping is set and auto suggestion is disabled.
        """
        if self._grouping is None:
            if auto_suggest_if_missing:
                self._ensure_grouping()
            else:
                raise ValueError("Grouping is not set. Call suggest_grouping() or set_grouping() first.")
        return self._ensure_ssa().signal_reconstruction_plot(
            show_variance_change_points=show_variance_change_points
        )

    def get_change_point_plot(self, auto_suggest_if_missing: bool = True) -> go.Figure:
        """Get Step-2 change-point plot from grouped reconstruction.

        Args:
            auto_suggest_if_missing: Whether to auto-suggest grouping if absent.

        Returns:
            Plotly change-point figure.
        """
        if self._grouping is None and auto_suggest_if_missing:
            self._ensure_grouping()
        return self._ensure_ssa().change_point_plot()

    def get_change_points(self, auto_suggest_if_missing: bool = True) -> dict[str, list[int]]:
        """Return detected trend, seasonal, and residual-variance change points."""
        if self._grouping is None and auto_suggest_if_missing:
            self._ensure_grouping()
        return self._ensure_ssa().get_change_points()

    def get_variance_change_points(
        self,
        auto_suggest_if_missing: bool = True,
    ) -> list[int]:
        """Return zero-based residual-variance change-point indices."""
        if self._grouping is None and auto_suggest_if_missing:
            self._ensure_grouping()
        return self._ensure_ssa().get_variance_change_points()

    def get_variance_change_point_timestamps(
        self,
        auto_suggest_if_missing: bool = True,
    ) -> list[object]:
        """Return timestamps for detected residual-variance change points."""
        if self._grouping is None and auto_suggest_if_missing:
            self._ensure_grouping()
        return self._ensure_ssa().get_variance_change_point_timestamps()

    def get_loess_plot(self, fraction: float | None = None) -> go.Figure:
        """Get LOESS verification plot for the reconstructed signal.

        Args:
            fraction: LOESS fraction in ``(0, 1]``. When omitted, uses config
                ``loess.default_fraction``.

        Returns:
            Plotly figure with raw and LOESS-smoothed signals.
        """
        if fraction is None:
            fraction = float(ConfigurationManager.get("loess.default_fraction", 0.05))
        return self._ensure_ssa().loess_smother(float(fraction))

    def get_noise_kde_plot(
        self,
        bandwidth: str | float = "scott",
        auto_suggest_if_missing: bool = True,
    ) -> go.Figure:
        """Get a KDE plot for the reconstructed Noise component.

        Args:
            bandwidth: ``scipy.stats.gaussian_kde`` bandwidth specification
                (for example ``"scott"``, ``"silverman"``, or a scalar).
            auto_suggest_if_missing: Whether to auto-suggest grouping if absent.

        Returns:
            Plotly figure with KDE of noise values.

        Raises:
            ValueError: If noise series is unavailable.
        """
        if self._grouping is None:
            if auto_suggest_if_missing:
                self._ensure_grouping()
            else:
                raise ValueError("Grouping is not set. Call suggest_grouping() or set_grouping() first.")

        noise = self._ensure_ssa().get_reconstructed_series("noise")
        if noise is None:
            raise ValueError("Noise series is unavailable. Ensure your grouping includes a Noise group.")

        values = noise.dropna().values.astype(float)
        if values.size < 2:
            raise ValueError("Noise series needs at least two values for KDE plotting.")

        kde = stats.gaussian_kde(values, bw_method=bandwidth)
        x_grid = np.linspace(values.min(), values.max(), 300)
        y_density = kde(x_grid)

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=x_grid,
                y=y_density,
                mode="lines",
                name="Noise KDE",
                line=dict(color="#d62728", width=2),
            )
        )
        fig.update_layout(
            title="Noise Component KDE",
            xaxis_title="Noise value",
            yaxis_title="Density",
            template="plotly_white",
        )
        return fig

    def get_reconstruction_metadata(self, auto_suggest_if_missing: bool = True) -> dict[str, Any]:
        """Return reconstruction diagnostics with explicit variance semantics.

        ``explained_variance_percent`` and ``spectral_share_percent`` are
        eigenvalue-derived component shares. The ``observation_scale_*`` fields
        use residual sum of squares on the SSA-preprocessed Trend/Seasonality
        reconstruction and are the cross-method reconstruction-variance
        metrics.

        Args:
            auto_suggest_if_missing: Whether to auto-suggest grouping if absent.

        Returns:
            Dictionary containing spectral shares, reconstruction variance,
            variance change points, and Durbin-Watson.
        """
        if self._grouping is None and auto_suggest_if_missing:
            self._ensure_grouping()

        ssa = self._ensure_ssa()
        grouping = self.get_grouping()

        if grouping:
            _ = ssa.signal_reconstruction_plot()

        explained_variance = {
            name: float(ssa.explained_variance_by_group(name))
            for name in grouping.keys()
        }
        variance_attribution = ssa.get_variance_attribution()

        return {
            "grouping": grouping,
            "explained_variance_percent": explained_variance,
            "spectral_share_percent": dict(
                variance_attribution["spectral_share_percent"]
            ),
            "observation_scale_explained_variance_percent": float(
                variance_attribution[
                    "reconstruction_explained_variance_percent"
                ]
            ),
            "observation_scale_unexplained_variance_percent": float(
                variance_attribution[
                    "reconstruction_unexplained_variance_percent"
                ]
            ),
            "durbin_watson": getattr(ssa, "_durbin_watson", None),
            "variance_change_points": ssa.get_variance_change_points(),
            "variance_change_point_timestamps": ssa.get_variance_change_point_timestamps(),
            "variance_attribution": variance_attribution,
            "process_analysis": ssa.get_process_analysis().to_dict(),
        }

    def export_components_dataframe(self, auto_suggest_if_missing: bool = True) -> pd.DataFrame:
        """Export timestamp, trend, seasonality, and noise components as a DataFrame.

        Args:
            auto_suggest_if_missing: Whether to auto-suggest grouping if absent.

        Returns:
            DataFrame with ``timestamp``, ``Trend``, ``Seasonality``, and ``Noise``
            columns where available.
        """
        if self._grouping is None and auto_suggest_if_missing:
            self._ensure_grouping()

        ssa = self._ensure_ssa()
        frame = pd.DataFrame({"timestamp": self._series.index})

        trend = ssa.get_reconstructed_series("trend")
        seasonality = ssa.get_reconstructed_series("seasonality")
        noise = ssa.get_reconstructed_series("noise")
        persistence = ssa.get_reconstructed_series("persistence")

        frame["Trend"] = trend.values if trend is not None else np.nan
        frame["Seasonality"] = seasonality.values if seasonality is not None else np.nan
        frame["Persistence"] = persistence.values if persistence is not None else np.nan
        frame["Noise"] = noise.values if noise is not None else np.nan
        return frame

    def _build_step3_summary(self, eps: float = 1e-12) -> SSAResultSummary:
        """Create a Step-3 summary object for rank diagnostics.

        Args:
            eps: Numerical floor used in AIC-related log computations.

        Returns:
            Prepared :class:`SSAResultSummary` instance.
        """
        self._ensure_grouping()
        return SSAResultSummary(self._ensure_ssa(), self._series, self.get_window(), eps=eps)

    def get_variance_explained_plot(self) -> go.Figure:
        """Get Step-3 cumulative explained-variance-by-rank plot.

        Returns:
            Plotly figure from :class:`SSAResultSummary`.
        """
        return self._build_step3_summary().plot_variance_explained()

    def get_noise_variance_plot(self) -> go.Figure:
        """Get Step-3 remaining-noise-variance-by-rank plot.

        Returns:
            Plotly figure from :class:`SSAResultSummary`.
        """
        return self._build_step3_summary().plot_noise_variance()

    def generate_observation_text(self) -> str:
        """Get the auto-generated observation narrative for Step 3.

        Returns:
            Multi-paragraph text combining sampling, statistics, decomposition,
            and residual-diagnostic interpretation.
        """
        ssa = self._ensure_ssa()
        analysis = ssa.get_process_analysis()
        if analysis.decomposition_suitability.status == "unsuitable":
            return SSAResultSummary(
                ssa_obj=ssa,
                series=self._series,
                window_size=self.get_window(),
            ).build_observation_text()
        return self._build_step3_summary().build_observation_text()
