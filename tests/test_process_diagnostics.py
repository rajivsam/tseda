import numpy as np
import pandas as pd
import pytest

from tseda.decomposition.process_diagnostics import (
    analyze_process,
    monte_carlo_persistence_percentile,
)
from tseda.decomposition.process_guidance import (
    STOCHASTIC_PERSISTENCE_WARNING,
    stochastic_persistence_stop_message,
)
from tseda.notebook_api import NotebookThreeStepAPI, load_series_from_csv


@pytest.mark.parametrize(("generator", "parameter", "sample_count"), [
    ("white", None, 60),
    ("white", None, 400),
    ("ar1_noise", 0.1, 60),
    ("ar1_noise", 0.3, 400),
    ("ma1_noise", 0.1, 60),
    ("ma1_noise", 0.3, 400),
])
def test_hand_picked_noise_contract(generator, parameter, sample_count):
    rng = np.random.default_rng(20261216 + sample_count)
    innovations = rng.standard_normal(sample_count + (1 if generator == "ma1_noise" else 0))
    if generator == "white":
        values = innovations[:sample_count]
    elif generator == "ar1_noise":
        values = np.empty(sample_count)
        values[0] = innovations[0] / np.sqrt(1.0 - parameter**2)
        for index in range(1, sample_count):
            values[index] = parameter * values[index - 1] + innovations[index]
    else:
        values = innovations[1:] + parameter * innovations[:-1]

    result = analyze_process(
        pd.Series(values, index=pd.date_range("2024-01-01", periods=sample_count, freq="D")),
        window=10,
        scope="full_series",
    )

    assert result.process_classification.label == "noise"


@pytest.mark.parametrize(("generator", "expected"), [
    ("random_walk", "persistence"),
    ("persistent_ar", "persistence"),
    ("weak_trend", "structure"),
    ("weak_periodicity", "structure"),
    ("variance_shift", "structure"),
])
def test_hand_picked_persistence_and_structure_contract(generator, expected):
    rng = np.random.default_rng(20261216)
    sample_count = 240
    time = np.arange(sample_count, dtype=float)

    if generator == "random_walk":
        values = np.cumsum(rng.standard_normal(sample_count))
    elif generator == "persistent_ar":
        innovations = rng.standard_normal(sample_count)
        values = np.empty(sample_count)
        values[0] = innovations[0] / np.sqrt(1.0 - 0.8**2)
        for index in range(1, sample_count):
            values[index] = 0.8 * values[index - 1] + innovations[index]
    elif generator == "weak_trend":
        trend = 0.15 * time
        values = trend + rng.standard_normal(sample_count) * np.std(trend)
    elif generator == "weak_periodicity":
        period = 7.0
        seasonality = 1.5 * np.sin(2.0 * np.pi * time / period)
        values = seasonality + rng.standard_normal(sample_count) * np.std(seasonality)
    else:
        trend = 2.0 / (1.0 + np.exp(-np.linspace(-3.0, 3.0, sample_count)))
        noise_scale = np.where(time < sample_count // 2, 0.5, 2.0)
        values = trend + rng.standard_normal(sample_count) * np.std(trend) * noise_scale

    result = analyze_process(
        pd.Series(values, index=pd.date_range("2024-01-01", periods=sample_count, freq="D")),
        window=10,
        scope="full_series",
    )

    assert result.process_classification.label == expected


@pytest.mark.parametrize("sample_count", [60, 150, 240, 400])
@pytest.mark.parametrize("cadence", ["D", "h"])
def test_white_noise_is_classified_as_diffuse_noise(sample_count, cadence):
    rng = np.random.default_rng(42 + sample_count)
    window = 24 if cadence == "h" else 10
    series = pd.Series(
        rng.standard_normal(sample_count),
        index=pd.date_range("2024-01-01", periods=sample_count, freq=cadence),
    )

    result = analyze_process(series, window=window, scope="full_series")

    assert result.process_classification.label == "noise"
    assert result.process_classification.legacy_label == "diffuse_noise"
    assert result.decomposition_suitability.status == "unsuitable"
    assert result.periodic_components == []


@pytest.mark.parametrize(("model", "parameter"), [
    ("ar1", 0.1),
    ("ar1", 0.2),
    ("ar1", 0.3),
    ("ma1", 0.1),
    ("ma1", 0.2),
    ("ma1", 0.3),
])
@pytest.mark.parametrize("sample_count", [60, 150, 400])
def test_finite_memory_noise_is_diffuse(model, parameter, sample_count):
    rng = np.random.default_rng(20261216 + sample_count + int(parameter * 10))
    innovations = rng.standard_normal(sample_count + (1 if model == "ma1" else 0))
    if model == "ar1":
        values = np.empty(sample_count)
        values[0] = innovations[0] / np.sqrt(1.0 - parameter**2)
        for index in range(1, sample_count):
            values[index] = parameter * values[index - 1] + innovations[index]
    else:
        values = innovations[1:] + parameter * innovations[:-1]

    result = analyze_process(
        pd.Series(values, index=pd.date_range("2024-01-01", periods=sample_count, freq="D")),
        window=10,
        scope="full_series",
    )

    assert result.process_classification.label == "noise"
    assert result.process_classification.legacy_label == "diffuse_noise"


def test_random_walk_is_persistent_and_never_seasonal():
    rng = np.random.default_rng(7)
    series = pd.Series(
        np.cumsum(rng.standard_normal(240)),
        index=pd.date_range("2024-01-01", periods=240, freq="h"),
    )
    api = NotebookThreeStepAPI(series, window=24, apply_window_refinement=False)

    result = api._ensure_ssa().get_process_analysis()

    assert result.process_classification.label == "persistence"
    assert result.process_classification.legacy_label == "stochastic_persistence"
    assert result.persistent_components
    assert result.periodic_components == []
    with pytest.raises(ValueError, match="pareidolia"):
        api.suggest_grouping()


@pytest.mark.parametrize(("sample_count", "seed"), [(60, 2), (150, 0), (400, 0)])
def test_ar1_high_persistence_stops_before_grouping(sample_count, seed):
    rng = np.random.default_rng(seed)
    innovations = rng.standard_normal(sample_count)
    values = np.empty(sample_count)
    values[0] = innovations[0] / np.sqrt(1.0 - 0.8**2)
    for index in range(1, sample_count):
        values[index] = 0.8 * values[index - 1] + innovations[index]
    api = NotebookThreeStepAPI(
        pd.Series(
            values,
            index=pd.date_range("2024-01-01", periods=sample_count, freq="D"),
        ),
        apply_window_refinement=False,
    )

    suitability = api.get_suitability_result()
    analysis = api._ensure_ssa().get_process_analysis()

    assert analysis.process_classification.label == "persistence"
    assert analysis.process_classification.legacy_label == "stochastic_persistence"
    assert analysis.process_classification.subtype == "high_persistence_ar"
    assert suitability.is_suitable is False
    assert analysis.periodic_components == []
    with pytest.raises(ValueError, match="pareidolia"):
        api.suggest_grouping()


@pytest.mark.parametrize("sample_count", [60, 150, 400])
def test_noisy_logistic_trend_is_structure(sample_count):
    rng = np.random.default_rng(20261215 + sample_count)
    trend = 2.0 / (1.0 + np.exp(-np.linspace(-3.0, 3.0, sample_count)))
    observed = trend + rng.standard_normal(sample_count) * np.std(trend) / np.sqrt(5.0)
    series = pd.Series(
        observed,
        index=pd.date_range("2024-01-01", periods=sample_count, freq="D"),
    )

    result = analyze_process(series, window=24, scope="full_series")

    assert result.process_classification.label == "structure"
    assert result.process_classification.subtype == "deterministic_trend"
    assert result.decomposition_suitability.status == "suitable"
    assert result.periodic_components == []
    assert result.persistent_components == []


@pytest.mark.parametrize("sample_count", [60, 150, 400])
def test_variance_shift_is_structure_not_noise(sample_count):
    rng = np.random.default_rng(20261216 + sample_count)
    time = np.arange(sample_count, dtype=float)
    trend = 2.0 / (1.0 + np.exp(-np.linspace(-3.0, 3.0, sample_count)))
    noise_scale = np.where(time < sample_count // 2, 0.5, 2.0)
    values = trend + rng.standard_normal(sample_count) * np.std(trend) * noise_scale

    result = analyze_process(
        pd.Series(values, index=pd.date_range("2024-01-01", periods=sample_count, freq="D")),
        window=10,
        scope="full_series",
    )

    assert result.process_classification.label == "structure"


def test_drifted_random_walk_is_stopped_or_qualified():
    rng = np.random.default_rng(20261214)
    series = pd.Series(
        np.cumsum(0.1 + rng.standard_normal(240)),
        index=pd.date_range("2024-01-01", periods=240, freq="D"),
    )
    api = NotebookThreeStepAPI(series, window=24, apply_window_refinement=False)

    result = api._ensure_ssa().get_process_analysis(scope="full_series")

    assert result.process_classification.label in {
        "persistence",
        "unidentified",
    }
    assert result.periodic_components == []
    assert result.decomposition_suitability.status in {"unsuitable", "indeterminate"}


def test_sufficient_adf_lag_keeps_ar1_from_linear_trend_override():
    rng = np.random.default_rng(20261421)
    innovations = rng.standard_normal(150)
    values = np.empty(150)
    values[0] = innovations[0] / np.sqrt(1.0 - 0.8**2)
    for index in range(1, len(values)):
        values[index] = 0.8 * values[index - 1] + innovations[index]

    result = analyze_process(
        pd.Series(
            values,
            index=pd.date_range("2024-01-01", periods=len(values), freq="D"),
        ),
        window=24,
    )

    assert result.process_classification.label == "persistence"
    assert result.process_classification.legacy_label == "stochastic_persistence"
    assert result.evidence.adf_level_pvalue is not None
    assert result.evidence.adf_level_pvalue > 0.05


def test_rejected_ar1_period_records_persistence_null_reason():
    rng = np.random.default_rng(0)
    innovations = rng.standard_normal(150)
    values = np.empty(150)
    values[0] = innovations[0] / np.sqrt(1.0 - 0.8**2)
    for index in range(1, len(values)):
        values[index] = 0.8 * values[index - 1] + innovations[index]

    result = analyze_process(
        pd.Series(
            values,
            index=pd.date_range("2024-01-01", periods=len(values), freq="D"),
        ),
        window=5,
        verify_periodicity=True,
    )

    assert result.periodic_components == []
    assert any(
        note.startswith("period_rejected_by_persistence_null")
        for note in result.evidence.notes
    )


def test_trend_and_periodic_series_has_verified_pair():
    t = np.arange(240)
    series = pd.Series(
        0.05 * t + 3.0 * np.sin(2 * np.pi * t / 12),
        index=pd.date_range("2024-01-01", periods=240, freq="D"),
    )

    result = analyze_process(
        series,
        window=12,
        scope="full_series",
        verify_periodicity=True,
    )

    assert result.process_classification.label == "structure"
    assert result.process_classification.legacy_label == "mixed"
    assert len(result.periodic_components) == 1
    component = result.periodic_components[0]
    assert abs(component.period - 12.0) <= 1.5
    assert component.eigenvalue_pair[1] == component.eigenvalue_pair[0] + 1
    assert component.cycle_count == 20.0


def test_goog_benchmark_is_not_classified_as_deterministic_seasonality():
    series = load_series_from_csv("data/hyndman_goog_daily_close.csv")
    api = NotebookThreeStepAPI(series, window=5, apply_window_refinement=False)

    result = api._ensure_ssa().get_process_analysis(scope="full_series")

    assert result.process_classification.label == "persistence"
    assert result.process_classification.legacy_label == "stochastic_persistence"
    assert result.periodic_components == []
    assert api._ensure_ssa().seasonality_check_heuristic() is False
    suitability = api.get_suitability_result()
    assert suitability.is_suitable is False
    assert suitability.status == "unsuitable"
    assert suitability.process_class == "persistence"
    with pytest.raises(ValueError, match="pareidolia"):
        api.suggest_grouping()
    with pytest.raises(ValueError, match="pareidolia"):
        api.set_grouping(grouping={"Persistence": [0], "Noise": [1, 2, 3, 4]})

    observation = api.generate_observation_text()
    assert "pareidolia" in observation
    assert STOCHASTIC_PERSISTENCE_WARNING in observation


def test_biomass_trend_override_has_no_persistence_group():
    series = load_series_from_csv(
        "data/trimmed_biomass - generated_biomass_MW_series.csv"
    )
    result = analyze_process(series, window=24, scope="full_series")

    assert result.process_classification.label == "structure"
    assert result.process_classification.legacy_label == "deterministic_trend"
    assert result.persistent_components == []


def test_monte_carlo_null_reports_random_walk_compatibility():
    rng = np.random.default_rng(9)
    values = np.cumsum(rng.standard_normal(120))

    percentile, status = monte_carlo_persistence_percentile(
        values,
        window=24,
        replicates=9,
        seed=11,
    )

    assert status == "completed"
    assert 0.0 <= percentile <= 1.0
    assert "pareidolia" in stochastic_persistence_stop_message()


def test_hyndsight_finds_seven_day_period():
    series = load_series_from_csv("data/hyndman_hyndsight_daily_pageviews.csv")
    api = NotebookThreeStepAPI(series, window=5, apply_window_refinement=False)

    result = analyze_process(
        series,
        window=5,
        scope="full_series",
        verify_periodicity=True,
    )
    grouping_result = api.suggest_grouping_with_window_autotune()

    assert result.process_classification.label == "structure"
    assert result.process_classification.legacy_label == "periodic"
    assert any(abs(component.period - 7.0) <= 0.5 for component in result.periodic_components)
    assert any(component.window >= 7 for component in result.periodic_components)
    assert grouping_result.final_window == 7
    assert {0, 1}.issubset(grouping_result.grouping["Seasonality"])
    assert grouping_result.reason in {
        "dw_satisfied",
        "period_verified_dw_outside_target",
    }


def test_nyc311_preserves_verified_periodic_harmonics():
    series = load_series_from_csv("data/ticket_resolution_hourly_nyc311.csv")
    api = NotebookThreeStepAPI(series, window=24, apply_window_refinement=False)

    result = api.suggest_grouping_with_window_autotune()

    periods = [component.period for component in api._ensure_ssa().get_process_analysis().periodic_components]
    assert any(abs(period - 24.0) <= 0.5 for period in periods)
    assert any(abs(period - 12.0) <= 0.5 for period in periods)
    assert 0 in result.grouping["Trend"]
    assert {1, 2, 3, 4}.issubset(result.grouping["Seasonality"])

    ssa = api._ensure_ssa()
    raw = ssa.get_reconstructed_series("raw_signal")
    seasonal = ssa.get_reconstructed_series("seasonality")
    assert raw is not None and seasonal is not None
    total_sum_of_squares = np.sum((raw.to_numpy() - raw.mean()) ** 2)
    residual_sum_of_squares = np.sum((raw.to_numpy() - seasonal.to_numpy()) ** 2)
    seasonal_r_squared = 100.0 * (1.0 - residual_sum_of_squares / total_sum_of_squares)
    assert seasonal_r_squared > 30.0


@pytest.mark.parametrize("period", [4, 7])
def test_periodic_only_control_has_no_false_trend(period):
    rng = np.random.default_rng(0)
    sample_count = 240
    time = np.arange(sample_count)
    seasonality = 3.0 * np.sin(2.0 * np.pi * time / period)
    observed = seasonality + rng.standard_normal(sample_count) * np.std(seasonality) / np.sqrt(5)
    api = NotebookThreeStepAPI(
        pd.Series(
            observed,
            index=pd.date_range("2024-01-01", periods=sample_count, freq="D"),
        ),
        apply_window_refinement=False,
    )

    result = api.suggest_grouping_with_window_autotune()

    assert result.final_window == period
    assert result.grouping["Seasonality"] == [0, 1]
    assert result.grouping["Trend"] == []


@pytest.mark.parametrize("period", [4, 7])
def test_periodic_pair_and_logistic_trend_keep_separate_groups(period):
    rng = np.random.default_rng(0)
    sample_count = 240
    time = np.arange(sample_count)
    trend = 4.0 / (1.0 + np.exp(-np.linspace(-3.0, 3.0, sample_count)))
    seasonality = 3.0 * np.sin(2.0 * np.pi * time / period)
    signal = trend + seasonality
    observed = signal + rng.standard_normal(sample_count) * np.std(signal) / np.sqrt(5)
    api = NotebookThreeStepAPI(
        pd.Series(
            observed,
            index=pd.date_range("2024-01-01", periods=sample_count, freq="D"),
        ),
        apply_window_refinement=False,
    )

    result = api.suggest_grouping_with_window_autotune()

    assert result.final_window == period
    assert {0, 1}.issubset(result.grouping["Seasonality"])
    assert result.grouping["Trend"]
    assert set(result.grouping["Trend"]).isdisjoint(result.grouping["Seasonality"])


def test_variance_attribution_exposes_all_scales_and_warns_about_separation():
    series = load_series_from_csv("data/monthly-car-sales.csv")
    api = NotebookThreeStepAPI(series, window=12, apply_window_refinement=False)
    grouping, _ = api.suggest_grouping()
    api.set_grouping(grouping)

    metadata = api.get_reconstruction_metadata()
    attribution = metadata["variance_attribution"]
    ssa = api._ensure_ssa()
    structural = ssa.get_reconstructed_series("structural_signal")
    trend = ssa.get_reconstructed_series("trend")
    seasonality = ssa.get_reconstructed_series("seasonality")

    assert structural is not None
    assert trend is not None
    assert seasonality is not None
    assert np.allclose(structural, trend + seasonality)
    assert metadata["observation_scale_explained_variance_percent"] == pytest.approx(
        100.0 * attribution["reconstruction_r_squared"]
    )
    assert attribution["scale"] == "ssa_preprocessed"
    assert set(attribution["spectral_share"]) == set(grouping)
    assert "Trend" in attribution["reconstruction_variance"]
    assert "Seasonality" in attribution["reconstruction_variance"]
    assert "Noise" in attribution["reconstruction_variance"]
    assert abs(sum(attribution["covariance_adjusted_share"].values()) - 1.0) < 1e-8
    assert isinstance(attribution["separation_warnings"], list)


def test_process_result_is_json_compatible():
    series = load_series_from_csv("data/hyndman_sunspot_monthly_area.csv")

    result = analyze_process(
        series,
        window=12,
        scope="full_series",
        verify_periodicity=True,
    ).to_dict()

    assert result["schema_version"] == "1.0"
    assert result["scope"] == "full_series"
    assert isinstance(result["process_classification"]["evidence"]["sample_count"], int)
    assert any(abs(item["period"] - 132.0) <= 4.0 for item in result["periodic_components"])
