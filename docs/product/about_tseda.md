# Summary of `tseda` - Features and Use

## About tseda

`tseda` is a process-assessment and time-series decomposition tool for operational data, forecasting support, and technical monitoring. It helps analysts decide whether deterministic SSA decomposition is defensible before they group or reconstruct variance components.

An online service, for example, may produce hourly demand or arrival counts. `tseda` can help distinguish diffuse noise, stochastic persistence, and organized structure. It can also provide a reproducible evidence trail for forecasting, capacity planning, maintenance timing, and operational review.

The package uses Singular Spectrum Analysis (SSA) after process and decomposition-suitability checks pass. SSA embeds the series by window length, separates spectral modes, and permits Trend, Seasonality, Persistence, and Noise reconstruction. Window selection and periodic verification remain separate, auditable steps.

Because analyses are often repeated, `tseda` also supports evidence capture and KMDS observation logging. The notebook API and Dash UI use the same process, decomposition, periodicity, and reporting contracts.

## Why is `tseda` useful?

The main value is a defensible routing decision before deterministic decomposition. `tseda` distinguishes:

- `noise`: diffuse SSA evidence, so deterministic grouping is stopped;
- `persistence`: affirmative stochastic-persistence evidence, so level decomposition is stopped;
- `structure`: valid organized, nonpersistent evidence that may proceed downstream;
- `unidentified`: invalid or outside-calibration evidence that should not proceed automatically.

This prevents two important failure modes: treating diffuse noise as structure and smoothing a random walk into apparent trend or seasonality.

When structure is supported, segmentation and SSA can identify a representative operating regime, trend and periodic components, residual noise, reconstruction quality, and change points. These outputs provide context for alert thresholds and operating-range review, but they are not converted into process classifications merely by visual appearance.

Maximum-value concentration bounds for bounded variables are not part of the current package workflow. The implementation also keeps process outcome, decomposition suitability, grouping success, reconstruction quality, and periodic verification as separate records.

## How does an analyst use `tseda`?

An analyst launches the Dash app or creates a `NotebookThreeStepAPI` and supplies a timestamped numeric series. `tseda` validates cadence, missing values, numeric content, series length, and analysis scope.

The workflow has three stages:

1. **Initial assessment** validates the input and returns the process route and decomposition suitability.
2. **Decomposition** applies SSA grouping and verified periodic analysis only when the route supports deterministic decomposition.
3. **Validation and logging** reports reconstruction, residual diagnostics, change points, and a versioned evidence record.

Full-series and active-regime assessments are reported separately. Active-regime analysis uses the reproducible PELT-selected target, while full-series analysis retains the complete input as a separate result.

`tseda` identifies seasonal structure with a two-part rule that is grounded in SSA and frequency-domain theory rather than a brittle one-size-fits-all heuristic. First, it looks for a near-equal adjacent eigenvalue pair in the leading SSA spectrum, which is the standard structural signal of a paired seasonal mode. Second, it applies a detrended spectral fallback: after removing a linear trend, it examines the dominant cyclical peak in the frequency domain and tests whether that peak is strong enough to explain a meaningful share of the seasonal-band power. This guards against false negatives on real seasonal series, while still rejecting pure noise and trend-dominated series.

## Algorithmic description: how trend and seasonality are determined

### 1) Trend / trend-cycle determination

The trend component is inferred from the SSA eigenvalue spectrum after the analysis window has been selected and, if necessary, refined.

1. Window construction and refinement
   - `NotebookThreeStepAPI._build_decomposition` builds an SSA model using the requested window.
   - If the smallest eigenvalue explains too much of the total variance (controlled by `window_refinement.min_tail_spread`), the window is doubled and recomputed until the tail spread is acceptable or the maximum practical limit is reached.
   - This keeps the decomposition from being dominated by an artificially flat spectrum.

2. Signal-pool selection
   - `AutomaticGroupingHeuristic.eligible_component_indices` chooses the initial signal pool from the leading eigenvalues.
   - The default method is `kneedle`: it converts the eigenvalues to log scale, normalizes them, and computes the largest positive distance from a straight-line baseline to find the elbow/noise floor.
   - If no elbow is found, the method falls back to a minimum signal count; a legacy `variance_threshold` mode remains available as a configurable alternative.

3. Initial group assignment
   - `AutomaticGroupingHeuristic.suggest_reconstruction` walks the eligible components from the largest eigenvalue downward.
   - If two adjacent eligible components form a near-equal pair (`is_near_equal_pair`), they are assigned to `Seasonality`; otherwise the component is assigned to `Trend`.
   - Components outside the signal pool become `Noise`.

4. DW-guided expansion
   - `SSADecomposition.suggest_reconstruction_groups` then computes the Durbin-Watson statistic for the residual noise.
   - If the noise residual is not yet in the acceptable range, the algorithm expands the assignment from the noise pool, one component at a time, while preserving the same near-equal-pair logic. This is the main operational meaning of “trend/trend-cycle” in the code: the dominant low-frequency structure is treated as trend until a stronger seasonal structure is explicitly identified.

In other words, the code does not search for a single fixed “trend formula.” It identifies the dominant low-frequency SSA components as the trend/trend-cycle pool and keeps those components separate from the seasonal pair and the residual noise.

### 2) Seasonality determination

Seasonality is determined by a two-stage rule that checks both SSA structure and the frequency-domain signature of recurring cyclical behavior.

1. SSA structural check
   - `SSADecomposition.seasonality_check_heuristic` calls `get_automatic_grouping_heuristic()` and then tests whether the leading eigen-spectrum contains a near-equal adjacent pair via `has_seasonal_pair(max_components=leading_eigenvalues_to_check)`.
   - This is the classical SSA indicator: a real seasonal mode often appears as a pair of nearly equal leading eigenvalues.
   - The configuration parameter `seasonality_heuristic.leading_eigenvalues_to_check` bounds the search window for that check.

2. Detrended spectral fallback
   - If the pair check is weak or absent, the code computes a Fourier-domain signal diagnostic in `_dominant_seasonal_power_ratio()`.
   - It removes a linear trend from the signal using a least-squares line fit and then centers the detrended series.
   - It computes the FFT magnitude spectrum and keeps only frequencies corresponding to recurring cycles, not low-frequency drift.
   - The seasonal band is defined by:
     - `min_seasonal_period_points`: shortest cycle length in samples;
     - `max_seasonal_period_fraction`: upper bound on the seasonal period, capped at roughly one third of the series length;
   - The ratio returned is the largest seasonal-band power component divided by total seasonal-band power.

3. Decision rule
   - `seasonality_check_heuristic` sets:
     - `pair_flag = has_seasonal_pair(...)`
     - `spectral_ratio = _dominant_seasonal_power_ratio(...)`
     - `pair_supported = pair_flag and spectral_ratio >= 0.5 * spectral_peak_threshold`
     - `spectral_supported = spectral_ratio >= spectral_peak_threshold`
   - The final seasonal verdict is `True` only when either:
     - a near-equal SSA pair is present and supported by non-trivial spectral concentration, or
     - the detrended spectral peak alone is strong enough to explain a meaningful share of seasonal-band power.
   - The threshold is configured by `seasonality_heuristic.spectral_peak_threshold`.

4. Grouping reconciliation
   - `SSADecomposition.suggest_reconstruction_groups` checks `self.seasonality_check_heuristic()` before finalizing the grouping.
   - If the seasonal verdict is `True` but the current assignment has no `Seasonality` bucket, the method assigns the leading eligible components into `Seasonality` (up to two indices) before recomputing the noise residual and DW fit.
   - This is the explicit bridge between the theory-grounded seasonal flag and the final reconstruction grouping.

This is deliberately not a crude “tune until it passes” rule. It combines a structural SSA signature with a detrended frequency-domain test, which is much closer to the classical time-series interpretation of seasonal structure: a real seasonal signal has both a characteristic SSA eigen-pair morphology and a concentration of energy at a recurring cycle after trend removal.

### Preliminary Analysis

The goal of this stage is to understand the signal before applying decomposition. The application presents a set of diagnostic views, including:

1. Signal histogram and kernel density estimate: the histogram summarizes where the signal is concentrated, with bin selection defaulting to Scott's rule unless the user explicitly chooses another rule in the notebook interface.
2. Signal box plot: this provides a compact five-number summary of the distribution over the observation window.
3. Raw signal plot: this gives a visual overview of the time series itself and highlights the variation we ultimately want to decompose into a small number of interpretable components.
4. Signal segmentation: the timeline is partitioned into contiguous segments with broadly similar statistical behavior. `tseda` uses change-point detection based on the PELT method to identify structural changes, such as shifts in level, volatility, or seasonality ([Killick, Fearnhead, and Eckley, 2012](https://doi.org/10.1080/01621459.2012.737745)). Broader context on offline change-point methods is provided by the review of [Truong, Oudre, and Vayatis (2020)](https://doi.org/10.1016/j.sigpro.2019.107299). Each segment represents a distinct operating regime and helps distinguish stable periods from changes that warrant closer attention.

   The segmentation step is not just descriptive; it shapes the rest of the analysis. For each segment, the system recommends a modeling approach based on the segment’s statistical profile: the linear `l2` model is preferred for trend-dominant or long, stable signals, while the kernelized RBF option is reserved for cases where the seasonal behavior is strongly non-normal, multimodal, or otherwise more complex. This recommendation logic follows the project’s literature review and established modeling guidance, and an advisor feature can explain the rationale in plain language.

   The analyst is not limited to a single segment. `tseda` makes it easy to inspect any regime in the series, and any segment can be selected for follow-up analysis. By default, the most recent segment is highlighted because it usually reflects the current operating conditions, but the interface also allows comparison with earlier segments when the analyst is interested in historical regime changes. This supports both current-state analysis and regime comparison.
   
   As a further refinement, the software identifies a reproducible operating regime through change-point detection. The analyst can select that regime as the active analysis target. Once process assessment and decomposition suitability pass, SSA reconstruction and downstream change-point analysis can be performed for that scope.

Trend and seasonal-amplitude change-point diagnostics may be reported after accepted reconstruction. Periodic phase/frequency changes are not currently verified by this basic change-point path. The full series remains available as context, but the active target is assessed and reported separately.

5. ACF and PACF plots: the application generates autocorrelation and partial autocorrelation diagnostics for the selected segment, with the most recent segment as the default focus. This is important because the decomposition step also defaults to the latest regime unless the analyst explicitly selects another segment. The result is a workflow that keeps the analysis anchored to present conditions while still enabling controlled comparisons across historical periods.

   If the final segment is too short to support a stable SSA decomposition, `tseda` uses a dedicated fallback. Instead of discarding the most recent observations, the implementation expands the final analysis window backward using a half-life-weighted look-back from the preceding segment. The current segment remains the anchor, while earlier observations from the previous regime are blended in with exponentially decreasing weights so that recent values retain more influence than older values. This logic is implemented in the segment-adjustment utilities using a half-life parameter and a cumulative weight threshold, and the adjusted segment is then used as the input to the downstream SSA analysis.

   In practical terms, the system checks whether the final segment meets the minimum support needed for the inferred cadence and, if not, it triggers the weighted fallback. This preserves enough context to stabilize the decomposition while still emphasizing the recent behavior that matters most for current analysis. The user is explicitly alerted when this adjustment is applied so the change in the effective analysis window is visible and auditable.

### Segment Decomposition

Segment decomposition occurs only after process assessment and suitability pass. A segment is a contiguous period with broadly similar statistical behavior; full-series and active-regime results remain separate contracts.

Singular spectrum analysis extracts variance components by constructing a trajectory matrix whose rows represent successive windows of the signal. The basis vectors of this matrix capture the dominant structure of the series, and the eigenspectrum helps distinguish between trend-like, seasonal, and noise-like behavior. The software applies these ideas to identify the components that best explain the variance in the selected regime.

In SSA, the window length is the key structural choice. It determines how many consecutive observations are embedded together when the trajectory matrix is formed. A good window is large enough to capture identifiable repeating structure, but not so large that distinct regimes or components become blurred together. This is why the system uses a heuristic procedure that starts from a cadence-based estimate and refines the window until the resulting decomposition is stable and informative.

Interested readers can refer to the [window selection algorithm document](../reference/window_selection_algorithm.md) for a more detailed explanation of the heuristic used to choose and refine the window.

Once a window size is selected and an eigen decomposition is obtained, `tseda` groups the extracted SSA components. Accepted structure can be assigned to Trend, Seasonality, Persistence, or Noise. Persistence is a process-level stop rather than ordinary SSA component grouping. Seasonality requires verified cycle support and an accepted oscillatory eigenpair, not merely smooth components or a large eigenvalue. These are the same SSA ideas described in the references cited in [window_selection_algorithm.md](../reference/window_selection_algorithm.md): seasonal structure is regular and recurring, and spectral magnitude is used as a proxy for how much variance a component explains.

At this stage, the analyst can also assess how well the decomposition explains the underlying signal. Two practical questions are especially relevant:

1. How much of the variation in the original series is explained by the extracted components, and can we visualize that contribution?
2. Can we validate the decomposition against another smoothing or trend-estimation method, such as LOESS, to check whether we recover a similar underlying signal?

The answer to both questions is yes. The decomposition panel includes visual diagnostics for explained variance and component structure, making it easier to see whether trend, seasonality, and noise are being separated in a meaningful way. LOESS can be used as a comparison tool, but it is not a direct substitute for SSA: in many implementations it requires additional tuning choices, including the smoothing span and an estimate of seasonal structure. By contrast, `tseda` keeps the SSA workflow interpretable and comparatively lightweight, with the main structural choice being the window length.

This is one of the strengths of the approach: analysts can inspect the variance explained by each component, check whether trend and seasonal structure remain distinct, and review the decomposition in a way that is both transparent and reproducible. The result is a workflow that supports model development, operational monitoring, and disciplined review without requiring a large number of tuning decisions at every step.

### Model Validation and Observation Logging

This stage focuses on checking whether the decomposition is meaningful and recording the analysis in a way that supports reproducibility and future comparison. The decomposition panel allows analysts to inspect how much variation is explained by each extracted component, compare the decomposition against other smoothing or trend-estimation methods such as LOESS when helpful, and review how the chosen window affects the decomposition itself.

A key part of validation is process and reconstruction evidence. Window selection, grouping, residual Durbin-Watson diagnostics, periodic verification, reconstruction variance, and change-point evidence remain separate checks. These observations do not replace the process route or infer a stronger process conclusion than the calibrated screen supports.

This is also where observation logging becomes essential. Because the decomposition workflow is iterative, it is important to preserve the reasoning behind each decision: the selected segment, the chosen window, the model comparison results, the diagnostic plots, and the component summaries. These observations provide a traceable record of what was tried, what was rejected, and why a particular decomposition was retained. This matters in domain applications where patterns repeat, staff turnover occurs, and the original reasoning can be lost over time.

The project therefore includes a structured observation framework that supports later review and retrieval through natural-language search. KMDS makes this possible by preserving the rationale and supporting evidence in a searchable form, so future analysts can revisit the decision process quickly and understand not only the final decomposition but also the reasoning behind it. This is especially important in operational settings, where long-lived monitoring pipelines and repeated analyses need an auditable trail of decisions.

In short, this stage is not just a final check; it is a record of analytical judgment. It ensures that the decomposition is not only interpretable, but also defensible, comparable across windows, and easy to revisit later when the underlying process or team context changes.

## Testing and evaluation across real-world datasets

`tseda` is evaluated with fixed hand-picked process cases, real-world datasets, and separate publication grounding simulations. A representative mix can include white and finite-memory noise, trends, periodic structure, variance shifts, persistent AR, and random walks.

Durbin-Watson is residual evidence for accepted grouping and reconstruction; it does not decide process classification. Power, false-positive rates, `unidentified` share, and application-specific class prevalence are reported for held-out or externally maintained simulations rather than claimed universally.

## Is there an example showing how to do this?

Yes. The [coffee example](../examples/coffee_example.md) demonstrates a stochastic-persistence stop. It does not present coffee prices as a successful SSA decomposition.

A complementary example is [car_sales_example.md](../examples/car_sales_example.md). It focuses on a monthly car sales series that displays clear cyclical movement without a fixed seasonal rhythm, which makes it a useful case for understanding trend-cycle behavior and how `tseda` validates the decomposition when the signal is not dominated by a regular seasonal component.

A further example is [biomass_power_gen_example.md](../examples/biomass_power_gen_example.md). It examines biomass power generation from the European electricity dataset and shows how a signal can be dominated by evolving trend behavior rather than stable seasonality. This is a useful case for analysts working with renewable-generation data, where structural change and regime shifts can be more informative than a recurring seasonal cycle.

The [white-noise example](../examples/white_noise_example.md) illustrates one
complementary stop case: a diffuse spectrum is unsuitable for deterministic SSA.
Random-walk-like stochastic persistence is a distinct stop case even when the
spectrum is highly concentrated. Visual smoothing can create pareidolia—apparent
patterns in random/stochastic variation—so `tseda` warns that this tool is not
the right exploration choice for the level process and recommends
random-walk, ARIMA/differenced, local-level, or state-space methods.


Notebook and UI workflows expose the same process outcomes, suitability state, scope selection, grouping, periodic verification, plots, and evidence capture. The notebook API supports export and custom analysis so a UI review can be reproduced in code.

## References

- Killick, R., Fearnhead, P., & Eckley, I. A. (2012). Optimal detection of changepoints with a linear computational cost. Journal of the American Statistical Association, 107(500), 1590-1598. https://doi.org/10.1080/01621459.2012.737745
- Truong, C., Oudre, L., & Vayatis, N. (2020). Selective review of offline change point detection methods. Signal Processing, 167, 107299. https://doi.org/10.1016/j.sigpro.2019.107299
