"""Singular Spectrum Analysis decomposition and reconstruction utilities."""

from __future__ import annotations

from ssalib import SingularSpectrumAnalysis
from matplotlib import pyplot as plt
import ruptures as rpt
from statsmodels.stats.stattools import durbin_watson
from statsmodels.nonparametric.smoothers_lowess import lowess
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go

from tseda.decomposition.automatic_grouping_heuristic import AutomaticGroupingHeuristic
from tseda.change_point.change_point_estimator import detect_variance_change_points
from tseda.config.config_loader import ConfigurationManager
from tseda.decomposition.process_diagnostics import (
    ProcessAnalysisResult,
    _periodic_pair_evidence,
    analyze_process,
)
from tseda.decomposition.variance_metrics import compute_reconstruction_variance


class SSADecomposition:
    """
    A class to perform Singular Spectrum Analysis (SSA) on a time series.
    """

    def __init__(self, series: pd.Series, window: int) -> None:
        """
        Initialize SSA decomposition for a timestamp-indexed series.

        Args:
            series: Input numeric series indexed by datetime.
            window: Window size for SSA trajectory matrix construction.
        """
        # Load seasonality heuristic leading eigenvalues from config
        self.SEASONALITY_HEURISTIC_LEADING_EIGENVALUES = ConfigurationManager.get(
            "seasonality_heuristic.leading_eigenvalues_to_check", 6
        )
        
        self._series = series
        self._window = window
        self._ssa = SingularSpectrumAnalysis(series, window=window)
        self._ssa.decompose()
        self._eigenvalues = self._ssa.eigenvalues
        self._total_variance = np.sum(self._eigenvalues)
        self._exp_var = {"var_comp-" + str(i) : (self._eigenvalues[i]/self._total_variance).item() for i in range(self._eigenvalues.shape[0])}
        self._cum_var = {"var_comp-" + str(i) : (np.sum(self._eigenvalues[:i+1])/self._total_variance).item() for i in range(self._eigenvalues.shape[0])}
        self._seasonality_check_heuristic = False
        self._reset_reconstruction_cache()
        self._process_analysis: ProcessAnalysisResult | None = None

    def _dominant_seasonal_power_ratio(
        self,
        min_period_points: int = 2,
        max_period_fraction: float = 0.33,
    ) -> float:
        """Return the normalized seasonal-band peak concentration.

        The spectral fallback is grounded in classical frequency-domain theory:
        after detrending the signal, a seasonal process concentrates a
        substantial fraction of its cyclic power in a recurring low-order mode.
        White noise spreads that energy broadly and does not produce a dominant
        seasonal-band peak.
        """
        values = pd.to_numeric(self._series, errors="coerce").dropna().to_numpy(dtype=float)
        if values.size < 8:
            return 0.0

        n = values.size
        t = np.arange(n, dtype=float)

        slope, intercept = np.polyfit(t, values, 1)
        detrended = values - (slope * t + intercept)
        if np.allclose(detrended, 0.0):
            detrended = values - np.mean(values)

        centered = detrended - np.mean(detrended)
        spectrum = np.fft.rfft(centered)
        power = np.abs(spectrum) ** 2
        freqs = np.fft.rfftfreq(n, d=1.0)
        if freqs.size == 0:
            return 0.0

        periods = np.divide(
            1.0,
            freqs,
            out=np.full_like(freqs, np.inf, dtype=float),
            where=freqs > 0.0,
        )

        max_period = max(float(min_period_points + 1.0), float(n) * float(max_period_fraction))
        seasonal_mask = (freqs > 0.0) & (periods >= max(2, int(min_period_points))) & (periods <= max_period)
        if not np.any(seasonal_mask):
            return 0.0

        seasonal_power = power[seasonal_mask]
        total_power = float(np.sum(seasonal_power))
        if total_power <= 0.0:
            return 0.0

        return float(np.max(seasonal_power) / total_power)

    def seasonality_check_heuristic(self) -> bool:
        """Return True when SSA structure and/or spectral evidence indicates seasonality.

        The SSA eigen-pair check remains the first structural indicator, but the
        detrended Fourier-domain signal is always computed as a verification step.
        This matters when a short or terminal segment does not produce a clean
        adjacent eigen-pair even though the underlying series is periodic. The
        spectral check tests whether the detrended signal has a dominant recuring
        cycle in the seasonal band; that gives an independent, theory-grounded
        validation of the seasonal interpretation.
        """
        analysis = self.get_process_analysis(verify_periodicity=True)
        self._seasonality_check_heuristic = bool(analysis.periodic_components)
        return self._seasonality_check_heuristic

    def get_process_analysis(
        self,
        scope: str = "active_regime",
        run_monte_carlo: bool = False,
        verify_periodicity: bool = False,
    ) -> ProcessAnalysisResult:
        """Return process routing, optionally with downstream period verification."""
        cached_has_periodicity = (
            self._process_analysis is not None
            and self._process_analysis.periodicity_verified
        )
        if (
            self._process_analysis is not None
            and self._process_analysis.scope == scope
            and (not run_monte_carlo or self._process_analysis.evidence.monte_carlo_status == "completed")
            and (not verify_periodicity or cached_has_periodicity)
        ):
            return self._process_analysis
        self._process_analysis = analyze_process(
            self._series,
            window=self._window,
            scope=scope,
            run_monte_carlo=run_monte_carlo,
            verify_periodicity=verify_periodicity,
        )
        return self._process_analysis

    def _filter_assignment_by_process(
        self,
        assignment: dict[str, list[int]],
    ) -> dict[str, list[int]]:
        """Remove singleton or stochastic-evidence 'seasonality' assignments."""
        filtered = {name: list(indices) for name, indices in assignment.items()}
        analysis = self.get_process_analysis()
        verified_pairs: set[tuple[int, int]] = set()
        for component in analysis.periodic_components:
            if component.window == self._window:
                verified_pairs.add(component.eigenvalue_pair)
                continue
            remapped = _periodic_pair_evidence(
                self._series,
                component.period,
                self._window,
                analysis.scope,
            )
            if remapped is not None:
                verified_pairs.add(remapped.eigenvalue_pair)
        verified_seasonal = sorted(
            {
                index
                for pair in verified_pairs
                for index in pair
            }
        )
        initial_seasonal = set(filtered.get("Seasonality", []))
        filtered["Trend"] = sorted(
            set(filtered.get("Trend", [])) - set(verified_seasonal)
        )
        trend_threshold = float(
            ConfigurationManager.get(
                "grouping_heuristic.min_trend_component_lag_one",
                0.97,
            )
        )
        trend_r_squared_threshold = float(
            ConfigurationManager.get(
                "grouping_heuristic.min_trend_component_r_squared",
                0.70,
            )
        )
        process_trend_r_squared = analysis.evidence.level_trend_r_squared
        process_trend_threshold = float(
            ConfigurationManager.get(
                "grouping_heuristic.min_series_trend_r_squared",
                0.03,
            )
        )
        structural_trend_supported = (
            process_trend_r_squared is not None
            and process_trend_r_squared
            >= float(
                ConfigurationManager.get(
                    "process_classification.min_deterministic_trend_r_squared",
                    0.30,
                )
            )
        )
        if (
            (
                analysis.process_classification.legacy_label == "mixed"
                or structural_trend_supported
            )
            and process_trend_r_squared is not None
            and process_trend_r_squared >= process_trend_threshold
        ):
            trend_r_squared_threshold = float(
                ConfigurationManager.get(
                    "grouping_heuristic.min_trend_component_r_squared_with_series_trend",
                    0.35,
                )
            )
        elif analysis.process_classification.legacy_label == "periodic":
            trend_r_squared_threshold = float(
                ConfigurationManager.get(
                    "grouping_heuristic.min_trend_component_r_squared_with_periodicity",
                    0.05,
                )
            )
        trend_candidates = list(range(self._window))
        verified_seasonal_set = set(verified_seasonal)
        trend_indices = [
            index
            for index in trend_candidates
            if index not in verified_seasonal_set
            and self._is_low_frequency_trend_component(
                index,
                trend_threshold,
                trend_r_squared_threshold,
            )
        ]
        verified_seasonal = [
            index for index in verified_seasonal if index not in trend_indices
        ]
        if len(verified_seasonal) == 1:
            anchor = verified_seasonal[0]
            eigenvalues = np.asarray(self._eigenvalues, dtype=float)
            pair_tolerance = float(
                ConfigurationManager.get(
                    "grouping_heuristic.pair_similarity_tolerance",
                    0.20,
                )
            )
            adjacent_candidates = [
                index
                for index in (anchor - 1, anchor + 1)
                if 0 <= index < self._window and index not in trend_indices
            ]
            for candidate in adjacent_candidates:
                larger = max(eigenvalues[anchor], eigenvalues[candidate])
                if larger > 0.0 and (
                    abs(eigenvalues[anchor] - eigenvalues[candidate]) / larger
                    <= pair_tolerance
                ):
                    verified_seasonal.append(candidate)
                    break
        eigenvalues = np.asarray(self._eigenvalues, dtype=float)
        pair_tolerance = float(
            ConfigurationManager.get(
                "grouping_heuristic.pair_similarity_tolerance",
                0.20,
            )
        )
        if (
            analysis.process_classification.legacy_label == "mixed"
            or structural_trend_supported
        ):
            verified_seasonal.extend(
                index
                for index in initial_seasonal
                if index not in trend_indices
            )
        elif analysis.periodic_components:
            additional = sorted(initial_seasonal - set(verified_seasonal))
            verified_seasonal.extend(
                index
                for index in additional
                if index not in trend_indices
                and (
                    index + 1 in additional
                    or index - 1 in additional
                )
            )
        filtered["Seasonality"] = sorted(set(verified_seasonal))
        filtered["Trend"] = trend_indices
        persistent_indices = sorted(
            {
                index
                for component in analysis.persistent_components
                for index in component.component_indices
                if index < self._window
            }
            - set(verified_seasonal)
            - set(trend_indices)
        )
        if persistent_indices:
            filtered["Persistence"] = persistent_indices
            filtered["Trend"] = [
                index for index in filtered["Trend"] if index not in set(persistent_indices)
            ]
            filtered["Seasonality"] = [
                index
                for index in filtered["Seasonality"]
                if index not in set(persistent_indices)
            ]
        assigned = (
            set(filtered["Trend"])
            | set(filtered["Seasonality"])
            | set(filtered.get("Persistence", []))
        )
        filtered["Noise"] = [
            index
            for index in range(self._window)
            if index not in assigned
        ]
        return filtered

    def _is_low_frequency_trend_component(
        self,
        component_index: int,
        min_lag_one: float,
        min_trend_r_squared: float,
    ) -> bool:
        """Return whether a singleton reconstruction behaves like a trend."""
        self._ssa.reconstruct({"Candidate": [component_index]})
        component = pd.to_numeric(
            self._ssa.to_frame()["Candidate"],
            errors="coerce",
        ).dropna().to_numpy(dtype=float)
        if component.size < 3 or np.std(component) <= np.finfo(float).eps:
            return False
        lag_one = float(np.corrcoef(component[:-1], component[1:])[0, 1])
        time = np.arange(component.size, dtype=float)
        fitted = np.polyval(np.polyfit(time, component, 1), time)
        total = float(np.sum((component - np.mean(component)) ** 2))
        trend_r_squared = (
            max(0.0, 1.0 - float(np.sum((component - fitted) ** 2)) / total)
            if total > np.finfo(float).eps
            else 0.0
        )
        return (
            np.isfinite(lag_one)
            and lag_one >= min_lag_one
            and trend_r_squared >= min_trend_r_squared
        )

    def get_automatic_grouping_heuristic(
        self,
        grouping_config: dict[str, int | float | str] | None = None,
    ) -> AutomaticGroupingHeuristic:
        """Return the automatic grouping heuristic for the current eigen spectrum.

        Args:
            grouping_config: Optional per-call overrides for
                ``grouping_heuristic.*`` settings.
        """
        overrides = grouping_config or {}
        pool_selection_method = overrides.get(
            "pool_selection_method",
            ConfigurationManager.get("grouping_heuristic.pool_selection_method", "kneedle"),
        )
        variance_threshold = overrides.get(
            "variance_threshold",
            ConfigurationManager.get("grouping_heuristic.variance_threshold", 0.10),
        )
        pair_similarity_tolerance = overrides.get(
            "pair_similarity_tolerance",
            ConfigurationManager.get("grouping_heuristic.pair_similarity_tolerance", 0.05),
        )
        kneedle_min_distance = overrides.get(
            "kneedle_min_distance",
            ConfigurationManager.get("grouping_heuristic.kneedle_min_distance", 0.03),
        )
        min_signal_components = overrides.get(
            "min_signal_components",
            ConfigurationManager.get("grouping_heuristic.min_signal_components", 1),
        )
        min_noise_components = overrides.get(
            "min_noise_components",
            ConfigurationManager.get("grouping_heuristic.min_noise_components", 2),
        )

        return AutomaticGroupingHeuristic(
            eigenvalues=np.asarray(self._eigenvalues, dtype=float),
            pool_selection_method=str(pool_selection_method),
            variance_threshold=variance_threshold,
            pair_similarity_tolerance=pair_similarity_tolerance,
            kneedle_min_distance=kneedle_min_distance,
            min_signal_components=int(min_signal_components),
            min_noise_components=int(min_noise_components),
        )

    def suggest_reconstruction_groups(
        self,
        grouping_config: dict[str, int | float | str] | None = None,
    ) -> tuple[dict[str, list[int]], bool]:
        """Return the best auto-inferred grouping and a Durbin-Watson satisfied flag.

        Starting from the threshold-based initial assignment, the method expands the
        assignment one component (or one seasonal pair) at a time until the
        Durbin-Watson statistic of the noise residual falls in [dw_low, dw_high] or the
        candidate pool is exhausted.  The assignment with the DW value closest to
        2.0 is returned.  When no assignment achieves a DW in range the flag is
        False, signalling the caller to prompt the user to try a different window.

        Side effect: leaves SSA reconstruction state set to the returned assignment.
        """
        # Load DW bounds from config
        dw_low = ConfigurationManager.get("noise_validation.dw_low", 1.5)
        dw_high = ConfigurationManager.get("noise_validation.dw_high", 2.5)
        
        heuristic = self.get_automatic_grouping_heuristic(grouping_config=grouping_config)
        assignment = heuristic.suggest_reconstruction()

        if self.seasonality_check_heuristic() and not assignment.get("Seasonality"):
            # The seasonality flag is intended to represent a final, theory-grounded
            # verdict from both the SSA eigen-pair structure and the detrended spectral
            # peak. When the initial grouping does not already assign a seasonal set,
            # we promote the leading eligible components into Seasonality before the
            # DW-guided expansion step so the final grouping reflects the seasonal
            # evidence rather than only the raw pair heuristic.
            eligible = heuristic.eligible_component_indices()
            seasonal_candidates = [idx for idx in eligible if idx not in assignment.get("Trend", [])]
            if not seasonal_candidates:
                seasonal_candidates = list(eligible)

            this_seasonality = sorted(
                dict.fromkeys(seasonal_candidates[: min(2, len(seasonal_candidates))])
            )
            if this_seasonality:
                assignment["Seasonality"] = this_seasonality
                assignment["Trend"] = [
                    idx for idx in assignment.get("Trend", []) if idx not in this_seasonality
                ]
                assigned = set(assignment.get("Trend", [])) | set(assignment["Seasonality"])
                assignment["Noise"] = [
                    idx for idx in range(len(self._eigenvalues)) if idx not in assigned
                ]

        assignment = self._filter_assignment_by_process(assignment)
        dw = self._compute_dw_for_assignment(assignment)
        if dw is not None and dw_low <= dw <= dw_high:
            return assignment, True

        best_assignment = assignment
        best_dw_distance = abs(dw - 2.0) if dw is not None else float("inf")

        while True:
            previous_assignment = assignment
            expanded, did_expand = heuristic.suggest_next_expansion(assignment)
            if not did_expand:
                break
            assignment = self._filter_assignment_by_process(expanded)
            if assignment == previous_assignment:
                break
            dw = self._compute_dw_for_assignment(assignment)
            if dw is not None:
                dist = abs(dw - 2.0)
                if dist < best_dw_distance:
                    best_assignment = assignment
                    best_dw_distance = dist
                if dw_low <= dw <= dw_high:
                    best_assignment = self._filter_assignment_by_process(best_assignment)
                    return best_assignment, True

        if best_assignment is not assignment:
            self._compute_dw_for_assignment(best_assignment)
        best_assignment = self._filter_assignment_by_process(best_assignment)
        return best_assignment, False

    def _compute_dw_for_assignment(self, assignment: dict[str, list[int]]) -> float | None:
        """Set reconstruction to the given assignment and return the Durbin-Watson statistic.

        Returns None when the noise group is absent or empty (DW cannot be computed).
        """
        if not assignment.get("Noise"):
            return None
        filtered = {k: v for k, v in assignment.items() if v}
        self.set_reconstruction(filtered)
        self._ensure_reconstruction_cache()
        return self._durbin_watson

    def _reset_reconstruction_cache(self) -> None:
        """Clear cached reconstruction products so they are rebuilt from the latest grouping."""
        self._raw_signal = None
        self._smoothed_signal = None
        self._structural_signal = None
        self._noise_signal = None
        self._group_signals = {}
        self._durbin_watson = None
        self._variation_by_group = {}
        self._variance_change_points: list[int] | None = None

    def _build_reconstruction_cache(self) -> None:
        """Build cached reconstructed series for raw, smoothed, noise, and each named group."""
        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")

        signal_keys = [key for key in self._recon.keys() if key.casefold() != "noise"]
        structural_keys = [
            key
            for key in self._recon.keys()
            if key.casefold() in {"trend", "seasonality"}
        ]
        noise_keys = [key for key in self._recon.keys() if key.casefold() == "noise"]

        self._variation_by_group = {}
        for group_name, component_indices in self._recon.items():
            variation = 0.0
            for component_index in component_indices:
                component_key = f"var_comp-{component_index}"
                variation += self._exp_var.get(component_key, 0.0)
            self._variation_by_group[group_name] = variation * 100

        ssa_frame = self._ssa.to_frame()

        self._raw_signal = ssa_frame["ssa_preprocessed"].copy()
        self._group_signals = {
            group_name.casefold(): ssa_frame[group_name].copy()
            for group_name in signal_keys
        }
        self._smoothed_signal = (
            ssa_frame[signal_keys].sum(axis=1).copy() if signal_keys else None
        )
        self._structural_signal = (
            ssa_frame[structural_keys].sum(axis=1).copy()
            if structural_keys
            else None
        )

        if noise_keys:
            self._noise_signal = ssa_frame[noise_keys[0]].copy()
            self._durbin_watson = durbin_watson(self._noise_signal)
        else:
            self._noise_signal = None
            self._durbin_watson = None

    def _ensure_reconstruction_cache(self) -> None:
        """Build the reconstruction cache on first access."""
        if self._raw_signal is None:
            self._build_reconstruction_cache()

    def get_reconstructed_series(self, group_key: str) -> pd.Series | None:
        """Return a cached reconstructed series by case-insensitive group key.

        Args:
            group_key: Requested group label.

        Returns:
            Reconstructed series for the key, or None if unavailable.
        """
        self._ensure_reconstruction_cache()

        normalized_key = group_key.strip().casefold()
        if normalized_key in {"raw", "raw_signal", "raw signal"}:
            return self._raw_signal
        if normalized_key in {"smoothed", "smoothed_signal", "smoothed signal"}:
            return self._smoothed_signal
        if normalized_key in {
            "structural",
            "structural_signal",
            "structural signal",
        }:
            return self._structural_signal
        if normalized_key == "noise":
            return self._noise_signal
        return self._group_signals.get(normalized_key)

    def get_group_series(self, group_key: str) -> pd.Series | None:
        """Alias for get_reconstructed_series for external callers."""
        return self.get_reconstructed_series(group_key)

    def eigenplot(self) -> go.Figure:
        """
        Create the explained-variance-by-component line plot.

        Returns:
            Plotly figure with component explained variance.
        """
        df_eig = pd.DataFrame.from_dict(self._exp_var, orient="index").reset_index()
        df_eig.columns = ["component", "explained_variance"]
        # Create the line plot with markers
        fig = px.line(df_eig, x="component", y="explained_variance", markers=True)
        fig.update_layout(
            title={
            'text': "Eigen Value Variance",
            'y':0.9, # Position (0-1)
            'x':0.5, # Position (0-1)
            'xanchor': 'center',
            'yanchor': 'top',
            'font': dict(size=20)
            }
        )
        
        return fig
    
    def eigen_vector_plot(self) -> plt.Figure:
        """Return the SSA eigenvector matplotlib figure."""

        fig, axes = self._ssa.plot(kind='vectors')

        return fig
    
    def set_reconstruction(self, recon: dict[str, list[int]]) -> None:
        """
        Set decomposition groups used for signal reconstruction.

        Args:
            recon: Mapping of group names to component index lists.
        """
        self._reset_reconstruction_cache()
        self._recon = recon
        self._ssa.reconstruct(recon)
    
    def wcorr_plot(self) -> plt.Figure:
        """Create a plot of the w-correlation matrix."""
        
        fig, ax = self._ssa.plot(kind='wcorr', n_components=self._window)
        _ = ax.set_xlabel('Component Index')
        _ = ax.set_ylabel('Component Index')
        cbar = ax.collections[0].colorbar
        cbar.set_label('Weighted Correlation Values')
        return fig
    
    def _detect_variance_change_points(self) -> list[int]:
        """Detect variance shifts in the reconstructed residual series."""
        if self._variance_change_points is not None:
            return list(self._variance_change_points)

        self._ensure_reconstruction_cache()
        residual = self.get_reconstructed_series("noise")
        if residual is None:
            raw_signal = self.get_reconstructed_series("raw_signal")
            smoothed_signal = self.get_reconstructed_series("smoothed_signal")
            if raw_signal is None or smoothed_signal is None:
                self._variance_change_points = []
                return []
            residual = raw_signal - smoothed_signal

        penalty_multiplier = float(
            ConfigurationManager.get(
                "change_point_detection.variance_penalty_multiplier",
                2.0,
            )
        )
        min_segment_points = int(
            ConfigurationManager.get(
                "change_point_detection.variance_min_segment_points",
                10,
            )
        )
        self._variance_change_points = detect_variance_change_points(
            residual,
            penalty_multiplier=penalty_multiplier,
            min_segment_points=min_segment_points,
        )
        return list(self._variance_change_points)

    def get_variance_change_points(self) -> list[int]:
        """Return zero-based residual-variance change-point indices."""
        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")
        return self._detect_variance_change_points()

    def get_variance_change_point_timestamps(self) -> list[object]:
        """Return index labels corresponding to residual-variance change points."""
        return [self._series.index[idx] for idx in self.get_variance_change_points()]

    def get_variance_attribution(self) -> dict[str, object]:
        """Return spectral and observation-scale variance attribution by group."""
        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")
        self._ensure_reconstruction_cache()
        raw = self.get_reconstructed_series("raw_signal")
        if raw is None:
            raise ValueError("Raw reconstructed signal is unavailable.")
        raw_values = raw.to_numpy(dtype=float)
        total_variance = float(np.var(raw_values))
        if total_variance <= 0.0:
            raise ValueError("Raw reconstructed signal has no finite variance.")

        group_values: dict[str, np.ndarray] = {}
        spectral_share: dict[str, float] = {}
        for group_name, indices in self._recon.items():
            reconstructed = self.get_reconstructed_series(group_name)
            if reconstructed is None:
                continue
            group_values[group_name] = reconstructed.to_numpy(dtype=float)
            spectral_share[group_name] = float(
                sum(
                    self._exp_var.get(f"var_comp-{component_index}", 0.0)
                    for component_index in indices
                )
            )

        reconstructed_total = (
            sum(group_values.values())
            if group_values
            else np.zeros_like(raw_values, dtype=float)
        )
        full_reconstruction_residual = raw_values - reconstructed_total
        covariance_inputs = {**group_values, "Residual": full_reconstruction_residual}
        normalized_share = {
            group_name: float(np.var(values) / total_variance)
            for group_name, values in group_values.items()
        }
        covariance_adjusted_share: dict[str, float] = {}
        for group_name, values in covariance_inputs.items():
            covariance = float(np.var(values))
            for other_name, other_values in covariance_inputs.items():
                if other_name != group_name:
                    covariance += float(np.cov(values, other_values, ddof=0)[0, 1])
            covariance_adjusted_share[group_name] = covariance / total_variance

        warnings: list[str] = []
        if any(value < -1e-12 for value in covariance_adjusted_share.values()):
            warnings.append("negative_covariance_adjusted_attribution")
        full_residual_variance_ratio = float(
            np.var(full_reconstruction_residual) / total_variance
        )
        if full_residual_variance_ratio > 1e-6:
            warnings.append("nonzero_reconstruction_residual")

        structural_signal = self.get_reconstructed_series("structural_signal")
        if structural_signal is None:
            raise ValueError("Trend/Seasonality reconstructed signal is unavailable.")
        explained_percent, unexplained_percent = compute_reconstruction_variance(
            raw_values,
            structural_signal.to_numpy(dtype=float),
        )
        return {
            "scale": "ssa_preprocessed",
            "total_variance": total_variance,
            "spectral_share": spectral_share,
            "spectral_share_percent": {
                group_name: value * 100.0
                for group_name, value in spectral_share.items()
            },
            "reconstruction_variance": {
                group_name: float(np.var(values))
                for group_name, values in group_values.items()
            },
            "normalized_variance_share": normalized_share,
            "covariance_adjusted_share": covariance_adjusted_share,
            "residual_variance_ratio": unexplained_percent / 100.0,
            "reconstruction_r_squared": explained_percent / 100.0,
            "reconstruction_explained_variance_percent": explained_percent,
            "reconstruction_unexplained_variance_percent": unexplained_percent,
            "full_group_residual_variance_ratio": full_residual_variance_ratio,
            "separation_warnings": warnings,
        }

    def signal_reconstruction_plot(
        self,
        show_variance_change_points: bool = True,
    ) -> go.Figure:
        """Return a signal reconstruction plot for raw, smoothed, and grouped series.

        This call also refreshes and caches reconstruction products and updates
        the seasonality heuristic flag. Residual-variance change points are
        optionally shown as vertical markers.
        """

        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")

        self.seasonality_check_heuristic()
        self._ensure_reconstruction_cache()

        signal_keys = [key for key in self._recon.keys() if key.casefold() != "noise"]
        raw_signal = self.get_reconstructed_series("raw_signal")
        smoothed_signal = self.get_reconstructed_series("smoothed_signal")
        dates = self._series.index

        fig = go.Figure()

        if raw_signal is not None:
            fig.add_trace(go.Scatter(
                x=dates,
                y=raw_signal.values,
                mode="lines",
                name="Raw Signal",
                line=dict(color="#5a5a5a", width=1.5),
                opacity=0.7,
            ))

        if smoothed_signal is not None:
            fig.add_trace(go.Scatter(
                x=dates,
                y=smoothed_signal.values,
                mode="lines",
                name="Smoothed Signal",
                line=dict(color="#000000", width=2, dash="dash"),
            ))

        colors = ["#1b4f72", "#145a32", "#784212", "#4a235a", "#7b241c"]
        for i, key in enumerate(signal_keys):
            group_signal = self.get_reconstructed_series(key)
            if group_signal is not None:
                fig.add_trace(go.Scatter(
                    x=dates,
                    y=group_signal.values,
                    mode="lines",
                    name=key,
                    line=dict(width=1.5, color=colors[i % len(colors)]),
                ))

        if show_variance_change_points:
            for i, cp_idx in enumerate(self._detect_variance_change_points()):
                fig.add_vline(
                    x=float(pd.Timestamp(dates[cp_idx]).timestamp() * 1000),
                    line_dash="longdashdot",
                    line_color="#d62728",
                    annotation_text=f"V{i + 1}",
                    annotation_position="top right",
                )

        fig.update_layout(
            title="Signal Reconstruction by Group",
            xaxis_title="Date",
            yaxis_title="Signal",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )

        return fig

    def loess_smother(self, fraction: float) -> go.Figure:
        """Fit a LOESS curve to the SSA preprocessed signal.

        Args:
            fraction: Fraction of data used for each local regression in LOESS.

        Returns:
            Figure with raw and LOESS-smoothed signals.
        """

        if not 0 < fraction <= 1:
            raise ValueError("fraction must be in the interval (0, 1].")

        ssa_frame = self._ssa.to_frame()
        raw_signal = ssa_frame["ssa_preprocessed"]

        loess_signal = lowess(
            endog=raw_signal.values,
            exog=np.arange(len(raw_signal)),
            frac=fraction,
            return_sorted=False,
        )

        plot_df = pd.DataFrame(
            {
                "date": self._series.index,
                "Raw Signal": raw_signal.values,
                "LOESS Smoothed Signal": loess_signal,
            }
        )

        combined_df = plot_df.melt(
            id_vars="date",
            value_vars=["Raw Signal", "LOESS Smoothed Signal"],
            var_name="Series",
            value_name="Value",
        )

        fig = px.line(
            combined_df,
            x="date",
            y="Value",
            color="Series",
            title="Raw and LOESS Smoothed Signal",
            labels={"date": "Date", "Value": "Signal"},
        )

        return fig

    def _run_change_point_analysis(self) -> dict[str, list[int]]:
        """Run the internal change-point detection logic and return detected indices."""
        smoothed_signal = self.get_reconstructed_series("smoothed_signal")
        if smoothed_signal is None:
            smoothed_signal = self.get_reconstructed_series("raw_signal")

        n = len(smoothed_signal)
        penalty = float(np.log(max(n, 2)))

        def _pelt_on(signal_1d: np.ndarray) -> np.ndarray:
            std = float(np.std(signal_1d))
            normed = ((signal_1d - np.mean(signal_1d)) / std if std > 0.0 else signal_1d.copy())
            bkps = rpt.Pelt(model="l2").fit(normed.reshape(-1, 1)).predict(pen=penalty)
            return np.array([b for b in bkps if b < n], dtype=int)

        trend_signal = self._group_signals.get("trend", smoothed_signal)
        trend_change_points = _pelt_on(trend_signal.values.astype(float))
        self._change_points = trend_change_points

        seas_signal = self._group_signals.get("seasonality")
        seasonal_change_points: np.ndarray = np.array([], dtype=int)
        phase_change_points: np.ndarray = np.array([], dtype=int)

        def _dominant_period(signal: np.ndarray) -> float | None:
            if signal.size < 4:
                return None
            spectrum = np.fft.rfft(signal - np.mean(signal))
            magnitudes = np.abs(spectrum)
            if magnitudes.size <= 1:
                return None
            best_idx = int(np.argmax(magnitudes[1:]) + 1)
            freqs = np.fft.rfftfreq(signal.size, d=1.0)
            dominant_freq = freqs[best_idx]
            return 1.0 / dominant_freq if dominant_freq > 0 else None

        def _cross_correlation_lag(segment1: np.ndarray, segment2: np.ndarray) -> int:
            if segment1.size < 2 or segment2.size < 2:
                return 0
            centered1 = segment1 - np.mean(segment1)
            centered2 = segment2 - np.mean(segment2)
            corr = np.correlate(centered1, centered2, mode="full")
            return int(np.argmax(corr) - (segment1.size - 1))

        def _detect_phase_change_points() -> np.ndarray:
            if seas_signal is None or seas_signal.size < self._window * 2:
                return np.array([], dtype=int)

            phase_points: list[int] = []
            boundaries = list(range(0, n, self._window))
            if boundaries[-1] != n:
                boundaries.append(n)
            for seg_idx in range(len(boundaries) - 2):
                start = boundaries[seg_idx]
                boundary = boundaries[seg_idx + 1]
                end = boundaries[seg_idx + 2]
                segment1 = seas_signal.values[start:boundary].astype(float)
                segment2 = seas_signal.values[boundary:end].astype(float)
                if min(segment1.size, segment2.size) < max(4, int(self._window / 4)):
                    continue
                period = _dominant_period(np.concatenate([segment1, segment2]))
                if period is None:
                    continue
                lag = _cross_correlation_lag(segment1, segment2)
                threshold = max(1, int(round(period / 4)))
                if abs(lag) > threshold:
                    phase_points.append(boundary)
            return np.array(sorted(set(phase_points)), dtype=int)

        if seas_signal is not None:
            rms_envelope = (
                pd.Series(seas_signal.values.astype(float))
                .pow(2)
                .rolling(self._window, center=True, min_periods=1)
                .mean()
                .pow(0.5)
                .values
            )
            seasonal_change_points = _pelt_on(rms_envelope)
            phase_change_points = _detect_phase_change_points()

        return {
            "trend": trend_change_points.tolist(),
            "seasonal_amplitude": seasonal_change_points.tolist(),
            "seasonal_phase": phase_change_points.tolist(),
            "variance": self._detect_variance_change_points(),
        }

    def get_change_points(self) -> dict[str, list[int]]:
        """Return detected trend, seasonal, phase, and residual-variance changes."""
        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")
        self._ensure_reconstruction_cache()
        return self._run_change_point_analysis()

    def change_point_plot(self) -> go.Figure:
        """Return a change-point analysis plot using the smoothed signal.

        PELT is applied to structural and residual diagnostics:

        * **Trend shifts** \u2014 PELT on the z-score-normalised Trend component
          (``l2`` cost, penalty ``log(n)``).  Rendered as vertical *dashed* lines.
        * **Seasonal amplitude shifts** \u2014 PELT on the z-score-normalised
          rolling-RMS envelope of the Seasonality component, with a rolling
          window equal to the SSA window size (``l2`` cost, penalty ``log(n)``).
          Rendered as vertical *dotted* lines.
        * **Residual variance shifts** \u2014 PELT with a Gaussian cost on the
          reconstructed noise component. Rendered as red long-dash-dot lines.

        The smoothed signal (trend + all non-noise components) is plotted as a
        single continuous trace.  A plain-language summary of detected changes
        is appended below the plot.
        """
        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")

        self._ensure_reconstruction_cache()
        smoothed_signal = self.get_reconstructed_series("smoothed_signal")
        if smoothed_signal is None:
            smoothed_signal = self.get_reconstructed_series("raw_signal")
        if smoothed_signal is None:
            raise ValueError("Neither a reconstructed signal nor the raw signal is available.")
        source_label = (
            "Reconstructed Signal"
            if self._group_signals
            else "Raw Signal (noise-only grouping)"
        )
        dates = self._series.index
        n = len(smoothed_signal)
        penalty = float(np.log(max(n, 2)))

        def _pelt_on(signal_1d: np.ndarray) -> np.ndarray:
            """Z-normalise then run PELT; return interior breakpoint indices."""
            std = float(np.std(signal_1d))
            normed = ((signal_1d - np.mean(signal_1d)) / std
                      if std > 0.0 else signal_1d.copy())
            bkps = rpt.Pelt(model="l2").fit(normed.reshape(-1, 1)).predict(pen=penalty)
            return np.array([b for b in bkps if b < n], dtype=int)

        # --- Trend shift detection --------------------------------------------
        trend_signal = self._group_signals.get("trend", smoothed_signal)
        trend_change_points = _pelt_on(trend_signal.values.astype(float))
        self._change_points = trend_change_points  # backward-compatible attribute

        # --- Seasonal amplitude shift detection -------------------------------
        seas_signal = self._group_signals.get("seasonality")
        seasonal_change_points: np.ndarray = np.array([], dtype=int)
        phase_change_points: np.ndarray = np.array([], dtype=int)
        variance_change_points = np.array(self._detect_variance_change_points(), dtype=int)

        def _dominant_period(signal: np.ndarray) -> float | None:
            if signal.size < 4:
                return None
            spectrum = np.fft.rfft(signal - np.mean(signal))
            magnitudes = np.abs(spectrum)
            if magnitudes.size <= 1:
                return None
            best_idx = int(np.argmax(magnitudes[1:]) + 1)
            freqs = np.fft.rfftfreq(signal.size, d=1.0)
            dominant_freq = freqs[best_idx]
            return 1.0 / dominant_freq if dominant_freq > 0 else None

        def _cross_correlation_lag(segment1: np.ndarray, segment2: np.ndarray) -> int:
            if segment1.size < 2 or segment2.size < 2:
                return 0
            centered1 = segment1 - np.mean(segment1)
            centered2 = segment2 - np.mean(segment2)
            corr = np.correlate(centered1, centered2, mode="full")
            return int(np.argmax(corr) - (segment1.size - 1))

        def _detect_phase_change_points() -> np.ndarray:
            if seas_signal is None or seas_signal.size < self._window * 2:
                return np.array([], dtype=int)

            phase_points: list[int] = []
            boundaries = list(range(0, n, self._window))
            if boundaries[-1] != n:
                boundaries.append(n)
            for seg_idx in range(len(boundaries) - 2):
                start = boundaries[seg_idx]
                boundary = boundaries[seg_idx + 1]
                end = boundaries[seg_idx + 2]
                segment1 = seas_signal.values[start:boundary].astype(float)
                segment2 = seas_signal.values[boundary:end].astype(float)
                if min(segment1.size, segment2.size) < max(4, int(self._window / 4)):
                    continue
                period = _dominant_period(np.concatenate([segment1, segment2]))
                if period is None:
                    continue
                lag = _cross_correlation_lag(segment1, segment2)
                threshold = max(1, int(round(period / 4)))
                if abs(lag) > threshold:
                    phase_points.append(boundary)
            return np.array(sorted(set(phase_points)), dtype=int)

        if seas_signal is not None:
            rms_envelope = (
                pd.Series(seas_signal.values.astype(float))
                .pow(2)
                .rolling(self._window, center=True, min_periods=1)
                .mean()
                .pow(0.5)
                .values
            )
            seasonal_change_points = _pelt_on(rms_envelope)
            phase_change_points = _detect_phase_change_points()

        # --- Segment labels (stored for downstream consumers) -----------------
        segment_ids = np.ones(n, dtype=int)
        for seg_idx, bp in enumerate(trend_change_points):
            segment_ids[bp:] = seg_idx + 2
        segment_frame = pd.DataFrame(
            {
                "date": dates,
                source_label: smoothed_signal.values,
                "segment": [f"segment-{s}" for s in segment_ids],
            }
        )
        self._segment_frame = segment_frame

        # --- Figure -----------------------------------------------------------
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=smoothed_signal.values,
                mode="lines",
                name=source_label,
                line=dict(color="steelblue", width=2),
            )
        )

        def _ts_to_ms(idx: int) -> float:
            return float(pd.Timestamp(dates[idx]).timestamp() * 1000)

        # Trend change points \u2014 dashed lines, blue palette
        trend_colors = px.colors.qualitative.Plotly
        for i, cp_idx in enumerate(trend_change_points):
            fig.add_vline(
                x=_ts_to_ms(cp_idx),
                line_dash="dash",
                line_color=trend_colors[i % len(trend_colors)],
                annotation_text=f"T{i + 1}",
                annotation_position="top left" if i % 2 == 0 else "top right",
            )

        # Seasonal amplitude change points \u2014 dotted lines, warm palette
        seasonal_colors = px.colors.qualitative.Pastel
        for i, cp_idx in enumerate(seasonal_change_points):
            fig.add_vline(
                x=_ts_to_ms(cp_idx),
                line_dash="dot",
                line_color=seasonal_colors[i % len(seasonal_colors)],
                annotation_text=f"S{i + 1}",
                annotation_position="bottom left" if i % 2 == 0 else "bottom right",
            )

        # Seasonal phase change points \u2014 dashdot lines, purple palette
        phase_colors = px.colors.qualitative.Dark24
        for i, cp_idx in enumerate(phase_change_points):
            fig.add_vline(
                x=_ts_to_ms(cp_idx),
                line_dash="dashdot",
                line_color=phase_colors[i % len(phase_colors)],
                annotation_text=f"P{i + 1}",
                annotation_position="bottom left" if i % 2 == 0 else "bottom right",
            )

        # Residual variance change points \u2014 red long-dash-dot lines
        for i, cp_idx in enumerate(variance_change_points):
            fig.add_vline(
                x=_ts_to_ms(cp_idx),
                line_dash="longdashdot",
                line_color="#d62728",
                annotation_text=f"V{i + 1}",
                annotation_position="top left" if i % 2 == 0 else "top right",
            )

        # --- Plain-language summary annotations below the plot ----------------
        def _fmt_dates(indices: np.ndarray) -> str:
            if indices.size == 0:
                return "none detected"
            return ", ".join(
                str(dates[idx].date()) if hasattr(dates[idx], "date") else str(dates[idx])
                for idx in indices
            )

        trend_summary = (
            f"Trend shifts (- -): {_fmt_dates(trend_change_points)}"
        )
        seasonal_summary = (
            f"Seasonal amplitude shifts (\u00B7\u00B7\u00B7): {_fmt_dates(seasonal_change_points)}"
        )
        phase_summary = (
            f"Seasonal phase shifts (-\u00B7-): {_fmt_dates(phase_change_points)}"
        )
        variance_summary = (
            f"Residual variance shifts (-\u00B7- red): {_fmt_dates(variance_change_points)}"
        )

        summaries = [trend_summary, seasonal_summary, phase_summary, variance_summary]
        for row_idx, text in enumerate(summaries):
            fig.add_annotation(
                text=text,
                xref="paper", yref="paper",
                x=0.0,
                y=-0.22 - row_idx * 0.09,
                showarrow=False,
                font=dict(size=11),
                align="left",
                xanchor="left",
            )

        fig.update_layout(
            title="Change Point Analysis",
            xaxis_title="Date",
            yaxis_title="Signal",
            margin=dict(b=190),
        )

        return fig

    def explained_variance_by_group(self, group_name: str) -> float:
        """Return the explained variance (%) for a named reconstruction group.

        The lookup is case-insensitive. Returns 0.0 if the group is not present
        in the reconstruction map.

        Args:
            group_name (str): The group name as used in set_reconstruction().

        Returns:
            float: Explained variance percentage (0\u2013100).
        """
        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")
        self._ensure_reconstruction_cache()
        key = group_name.strip().casefold()
        for name, value in self._variation_by_group.items():
            if name.casefold() == key:
                return value
        return 0.0

    def explained_variance_trend(self) -> float:
        """Return the explained variance (%) attributed to the trend group.

        Searches for a reconstruction group whose name contains 'trend'
        (case-insensitive).

        Returns:
            float: Explained variance percentage (0\u2013100), or 0.0 if no trend
            group is defined.
        """
        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")
        self._ensure_reconstruction_cache()
        for name, value in self._variation_by_group.items():
            if "trend" in name.casefold():
                return value
        return 0.0

    def explained_variance_seasonality(self) -> float:
        """Return the explained variance (%) attributed to the seasonality group.

        Searches for a reconstruction group whose name contains 'season'
        (case-insensitive).

        Returns:
            float: Explained variance percentage (0\u2013100), or 0.0 if no
            seasonality group is defined.
        """
        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")
        self._ensure_reconstruction_cache()
        for name, value in self._variation_by_group.items():
            if "season" in name.casefold():
                return value
        return 0.0

    def explained_variance_noise(self) -> float:
        """Return the explained variance (%) attributed to the noise group.

        Searches for a reconstruction group whose name contains 'noise'
        (case-insensitive).

        Returns:
            float: Explained variance percentage (0\u2013100), or 0.0 if no noise
            group is defined.
        """
        if not hasattr(self, "_recon"):
            raise ValueError("Reconstruction map is not set. Call set_reconstruction() first.")
        self._ensure_reconstruction_cache()
        for name, value in self._variation_by_group.items():
            if "noise" in name.casefold():
                return value
        return 0.0
