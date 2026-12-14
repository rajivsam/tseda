import numpy as np
import pytest
from statsmodels.tsa.seasonal import MSTL, STL

from tseda.decomposition.variance_metrics import compute_reconstruction_variance
from tseda.notebook_api import NotebookThreeStepAPI, load_series_from_csv


COMPARISON_DATASETS = [
    ("monthly_car_sales", "data/monthly-car-sales.csv", 12),
    ("uci_air_quality_hourly_co", "data/uci_air_quality_hourly_co.csv", 24),
    (
        "hyndman_arrivals_quarterly_japan",
        "data/hyndman_arrivals_quarterly_japan.csv",
        4,
    ),
    (
        "hyndman_hyndsight_daily_pageviews",
        "data/hyndman_hyndsight_daily_pageviews.csv",
        7,
    ),
    (
        "hyndman_sunspot_monthly_area",
        "data/hyndman_sunspot_monthly_area.csv",
        132,
    ),
    ("ticket_resolution_hourly_nyc311", "data/ticket_resolution_hourly_nyc311.csv", 24),
]

SIMILARITY_TOLERANCE_PERCENT = 15.0


def test_default_alternatives_match_ssa_reconstruction_variance() -> None:
    for name, path, period in COMPARISON_DATASETS:
        series = load_series_from_csv(path)
        api = NotebookThreeStepAPI(series)

        suitability = api.get_suitability_result()
        assert suitability.is_suitable, (
            f"{name} must pass the initial suitability triage before decomposition comparison."
        )

        api.suggest_grouping_with_window_autotune()
        ssa = api._ensure_ssa()
        raw_signal = ssa.get_reconstructed_series("raw_signal")
        ssa_signal = ssa.get_reconstructed_series("structural_signal")
        assert raw_signal is not None
        assert ssa_signal is not None

        observed = raw_signal.to_numpy(dtype=float)
        ssa_explained, ssa_unexplained = compute_reconstruction_variance(
            observed,
            ssa_signal.to_numpy(dtype=float),
        )
        metadata = api.get_reconstruction_metadata(auto_suggest_if_missing=False)
        assert metadata["variance_attribution"]["scale"] == "ssa_preprocessed"
        spectral_signal_share = float(
            sum(
                value
                for group_name, value in metadata["spectral_share_percent"].items()
                if group_name.casefold() != "noise"
            )
        )
        assert metadata["observation_scale_explained_variance_percent"] == pytest.approx(
            ssa_explained
        )
        assert metadata["observation_scale_unexplained_variance_percent"] == pytest.approx(
            ssa_unexplained
        )
        if name == "ticket_resolution_hourly_nyc311":
            assert spectral_signal_share == pytest.approx(74.3537402520104)
            assert ssa_explained == pytest.approx(80.36960400417267)

        # The alternatives intentionally receive only the documented period.
        # All optional smoothing and robustness controls retain library defaults.
        stl_result = STL(observed, period=period).fit()
        mstl_result = MSTL(observed, periods=(period,)).fit()
        assert np.array_equal(np.asarray(stl_result.observed), observed)
        assert np.array_equal(np.asarray(mstl_result.observed), observed)
        stl_explained, stl_unexplained = compute_reconstruction_variance(
            observed,
            np.asarray(stl_result.trend) + np.asarray(stl_result.seasonal),
        )
        mstl_explained, mstl_unexplained = compute_reconstruction_variance(
            observed,
            np.asarray(mstl_result.trend) + np.asarray(mstl_result.seasonal),
        )

        assert np.isfinite(
            [
                ssa_explained,
                ssa_unexplained,
                stl_explained,
                stl_unexplained,
                mstl_explained,
                mstl_unexplained,
            ]
        ).all()
        assert ssa_explained + ssa_unexplained == pytest.approx(100.0)
        assert stl_explained + stl_unexplained == pytest.approx(100.0)
        assert mstl_explained + mstl_unexplained == pytest.approx(100.0)
        assert abs(ssa_explained - stl_explained) <= SIMILARITY_TOLERANCE_PERCENT
        assert abs(ssa_explained - mstl_explained) <= SIMILARITY_TOLERANCE_PERCENT
