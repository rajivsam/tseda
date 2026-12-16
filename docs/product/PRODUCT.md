# Product Overview

`tseda` is an enterprise-grade Python framework for analyst-guided time-series process assessment, SSA decomposition, diagnostics, and evidence capture. It helps analysts and data engineers decide whether deterministic decomposition is defensible, then exposes trend, seasonality, persistence, noise, and reconstruction evidence when supported.

## What it does

- Loads regularly sampled time-series data from CSV or built-in examples.
- Routes every valid analysis to `noise`, `persistence`, `structure`, or `unidentified` before downstream decomposition.
- Separates process assessment from decomposition suitability and reconstruction quality.
- Automatically selects SSA windows and supports deterministic grouping for suitable structured series.
- Verifies periodic components and detects trend or seasonal-amplitude shifts separately from the process route.
- Exports components and evidence records in tabular or versioned machine-readable forms.
- Integrates with the Dash UI and notebook API and supports KMDS ontology-backed observation lineage.

`tseda` has four explicit process outcomes. Diffuse noise is stopped as `noise`. Affirmative stochastic-persistence evidence routes to `persistence` and stops deterministic level decomposition. Valid organized, nonpersistent series route to `structure` and remain eligible for downstream Trend/Seasonality and periodic verification. Invalid or uncalibrated input routes to `unidentified`.

For stochastic-persistence series such as random walks, visual smoothing can create pareidolia: an apparent trend or cycle in random variation. `tseda` therefore directs the user to random-walk, ARIMA/differenced, local-level, or state-space methods rather than accepting a smoothing artifact.

## Primary users

- Data scientists who need reliable pre-processing for forecasting, anomaly detection, and signal modeling.
- Analytics engineers who need a reproducible decomposition workflow for operational pipelines.
- Decision intelligence teams that require audit-ready insights from time series diagnostics.

## Value proposition

- Reduces manual SSA tuning by providing window selection, grouping, and periodic verification for suitable series.
- Prevents deterministic decomposition from proceeding for diffuse noise or affirmative stochastic persistence.
- Keeps weak structure as a valid exploratory fallback rather than forcing it into persistence or noise.
- Produces export-ready components and evidence records for downstream review and compliance.

## Analysis procedure

`tseda` separates full-series assessment from active-regime assessment. Full-series mode analyzes the complete loaded observations. Active-regime mode analyzes the reproducible PELT-selected final regime and reports evidence for that scope without changing the full-series result.

The analytical target is explicit. Scope selection affects decomposition, ACF/PACF diagnostics, summaries, and reconstruction evidence, while process evidence remains a separate contract. A suitable process route can still fail grouping or reconstruction; an unsuitable route does not become suitable by changing the display scope.

When the final segment has too little history, `tseda` does not force an unstable estimate. Instead, it triggers a short-tail warning and applies a half-life-weighted lookback from the immediately preceding segment. The lookback uses the standard exponential-decay identity:

$$
\alpha = 1 - (1/2)^{1/h} \quad \text{and} \quad (1 - \alpha)^h = 0.5
$$

where $h$ is the effective half-life in observations. This makes the smoothing window interpretable in time units while preserving the recursive EWMA structure used in modern time-series software.

The design is consistent with Brown (1956), Holt (1957), the physical half-life concept introduced by Rutherford (1907), and the modern practitioner usage reflected in RiskMetrics and pandas `ewm(..., halflife=...)`. It is a segment-stability aid, not evidence that the process is structural, periodic, or persistent.
