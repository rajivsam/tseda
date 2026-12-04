import pandas as pd

from tseda.notebook_api import NotebookThreeStepAPI


def _build_daily_series(n: int = 96) -> pd.Series:
    index = pd.date_range("2023-01-01", periods=n, freq="D")
    values = [
        20.0 + 0.1 * i + 3.0 * ((i % 12) / 12.0)
        for i in range(n)
    ]
    return pd.Series(values, index=index)


def test_notebook_api_window_and_grouping_controls():
    series = _build_daily_series()
    api = NotebookThreeStepAPI(series)

    assert api.get_window() > 0

    new_window = api.set_window(12, apply_window_refinement=False)
    assert new_window == 12

    grouping, _ = api.suggest_grouping()
    assert isinstance(grouping, dict)
    assert api.get_grouping()


def test_notebook_api_supports_explicit_full_series_and_active_regime_modes(monkeypatch):
    series = _build_daily_series(n=72)
    calls = []

    def fail_if_segmented(*args, **kwargs):
        calls.append(True)
        raise AssertionError("full-series mode must bypass PELT")

    monkeypatch.setattr(
        "tseda.notebook_api._compute_ui_segment_boundaries",
        fail_if_segmented,
    )
    full_api = NotebookThreeStepAPI(
        series,
        window=12,
        apply_window_refinement=False,
        analysis_mode="full_series",
    )

    assert full_api.get_analysis_mode() == "full_series"
    assert full_api.series.equals(series)
    assert full_api.get_analysis_boundaries() == ([(0, 72)], (0, 72))
    assert calls == []


def test_notebook_api_can_switch_to_detected_active_regime(monkeypatch):
    series = _build_daily_series(n=240)
    monkeypatch.setattr(
        "tseda.notebook_api._compute_ui_segment_boundaries",
        lambda *args, **kwargs: [(0, 120), (120, 240)],
    )

    api = NotebookThreeStepAPI(
        series,
        window=12,
        apply_window_refinement=False,
        analysis_mode="active_regime",
    )

    assert api.get_analysis_mode() == "active_regime"
    assert api.series.equals(series.iloc[120:240])
    assert api.get_analysis_boundaries() == ([(0, 120), (120, 240)], (120, 240))

    assert api.set_analysis_mode("full_series", apply_window_refinement=False) == "full_series"
    assert api.series.equals(series)


def test_notebook_api_kde_bin_algorithm_and_step3_outputs():
    series = _build_daily_series()
    api = NotebookThreeStepAPI(series, window=12)

    kde_fig = api.get_kde_plot(bin_algorithm="scott")
    assert kde_fig is not None

    grouping, _ = api.suggest_grouping()
    api.set_grouping(grouping=grouping)

    var_fig = api.get_variance_explained_plot()
    txt = api.generate_observation_text()

    assert var_fig is not None
    assert isinstance(txt, str)
    assert len(txt) > 20


def test_notebook_api_exposes_variance_change_point_locations_and_plot_markers(monkeypatch):
    series = _build_daily_series(n=120)
    api = NotebookThreeStepAPI(series, window=12)
    grouping, _ = api.suggest_grouping()
    api.set_grouping(grouping=grouping)

    monkeypatch.setattr(api._ssa, "_variance_change_points", [60])

    assert api.get_variance_change_points() == [60]
    assert api.get_variance_change_point_timestamps() == [series.index[60]]

    fig = api.get_reconstruction_plot(show_variance_change_points=True)
    assert any(shape.line.color == "#d62728" for shape in fig.layout.shapes)
    assert "Residual-variance change point" in api.generate_observation_text()


def test_notebook_api_exposes_grouping_configuration_and_override():
    series = _build_daily_series()
    api = NotebookThreeStepAPI(series, window=12)

    grouping_cfg = api.get_grouping_heuristic_configuration()
    assert isinstance(grouping_cfg, dict)
    assert "pool_selection_method" in grouping_cfg

    grouping, dw_ok = api.suggest_grouping(
        grouping_config={
            "pool_selection_method": "variance_threshold",
            "variance_threshold": 0.10,
        }
    )
    assert isinstance(grouping, dict)
    assert isinstance(dw_ok, bool)


def test_notebook_api_grouping_window_autotune_returns_result_payload():
    series = _build_daily_series(n=180)
    api = NotebookThreeStepAPI(series, window=5, apply_window_refinement=False)

    result = api.suggest_grouping_with_window_autotune()

    assert isinstance(result.grouping, dict)
    assert isinstance(result.dw_in_range, bool)
    assert isinstance(result.windows_tried, list)
    assert len(result.windows_tried) >= 1
    assert result.initial_window == 5
    assert result.final_window == api.get_window()
    assert isinstance(result.reason, str)


def test_notebook_api_grouping_window_autotune_rejects_invalid_doubling_factor():
    series = _build_daily_series(n=120)
    api = NotebookThreeStepAPI(series, window=12, apply_window_refinement=False)

    try:
        api.suggest_grouping_with_window_autotune(doubling_factor=1)
        assert False, "Expected ValueError for invalid doubling_factor"
    except ValueError as exc:
        assert "doubling_factor" in str(exc)
