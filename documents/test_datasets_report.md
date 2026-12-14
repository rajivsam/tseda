# Test dataset report

This report exercises the comprehensive dataset validation workflow implemented in `tests/test_comprehensive_dataset.py`.
The observational benchmark contains exactly 10 real-world series.

## How to run

```bash
PYTHONPATH=src python -m tseda --generate-test-dataset-report --report-output documents/test_datasets_report.md
# or, when installed as a console script
tseda --generate-test-dataset-report --report-output documents/test_datasets_report.md
```

The command generates a Markdown summary and exits without starting the Dash UI.

## Scope and suitability terminology

**Full Process** classifies behavior over the complete loaded series. **Active Process** classifies only the selected final/current regime, using the shared PELT/chunk boundary rules and the half-life lookback when that final regime is too short. Active Process may therefore be `indeterminate` even when the full series has a confirmed pattern: the local segment may not contain enough complete cycles.

`indeterminate` means the package could not separate valid competing interpretations with the available scope, cadence, cycle count, or diagnostics. It is not evidence of no structure. `unsuitable` means the evidence does not support a deterministic SSA decomposition; diffuse noise is the canonical example. Stochastic persistence can still be classified reliably without being suitable for deterministic Trend/Seasonality extraction.

**Pareidolia guardrail.** Stochastic persistence is consistent with a random walk, persistent AR process, or another stochastic trend. For a pure random walk, visual smoothing can create pareidolia—the tendency to see meaningful patterns in random/stochastic variation. Do not interpret smooth SSA level modes as deterministic trend or seasonality. This tool is not the right exploration choice for the level process. Investigate a random-walk, ARIMA/differenced, local-level, or state-space model. If that analysis produces a separately defined residual, innovation, or differenced series, it may be submitted as a new analysis only after it independently passes cadence and identifiability checks.

## Dataset summary: 10 real-world series

Variance columns are observation-scale reconstruction $R^2$ and unexplained residual variance on the full SSA-preprocessed series. Per-group spectral shares remain available separately in reconstruction metadata.

| Dataset | Full Process | Active Process | Full Periods | Variance Change-Points | Trend | Seasonality | Persistence | Variance Explained (%) | Noise Variance (%) | Durbin-Watson |
|---|---|---|---|---|---|---|---|---:|---:|---:|
| coffee_prices | stochastic_persistence | stochastic_persistence | — | not applicable | rejected | rejected | — | 0.00 | 0.00 | n/a |
| trimmed_biomass | deterministic_trend | stochastic_persistence | — | 74 (2018-04-12 21:00:00+00:00 → 2018-07-02 22:00:00+00:00) | ✓ | ✓ | — | 84.52 | 15.48 | 0.00 |
| monthly_car_sales | periodic | stationary_irregular | 12.00, 6.00 | none | — | ✓ | — | 97.28 | 2.72 | 2.62 |
| uci_air_quality_hourly_co | periodic | periodic | 23.58 | 27 (2005-01-09 05:00:00 → 2005-04-03 18:00:00) | — | ✓ | — | 74.82 | 25.18 | 1.08 |
| ticket_resolution_hourly_nyc311 | periodic | periodic | 24.03, 12.02 | 10 (2026-04-10 05:00:00 → 2026-05-03 18:00:00) | ✓ | ✓ | — | 80.37 | 19.63 | 2.38 |
| hyndman_arrivals_quarterly_japan | periodic | periodic | 4.00 | 1 (2002-04-01 00:00:00) | — | ✓ | — | 97.29 | 2.71 | 2.06 |
| hyndman_goog_daily_close | stochastic_persistence | stochastic_persistence | — | not applicable | rejected | rejected | — | 0.00 | 0.00 | n/a |
| hyndman_hyndsight_daily_pageviews | periodic | periodic | 7.02 | 1 (2014-06-14 00:00:00) | — | ✓ | — | 85.89 | 14.11 | 1.29 |
| hyndman_sunspot_monthly_area | periodic | stochastic_persistence | 131.46 | 49 (1876-11-01 00:00:00 → 2015-03-01 00:00:00) | ✓ | ✓ | — | 73.42 | 26.58 | 1.26 |
| hyndman_usconsumption_quarterly_consumption | stationary_irregular | stochastic_persistence | — | not applicable | n/a | n/a | — | 0.00 | 0.00 | n/a |

## Ground-truth due diligence

The expected process classes and periods below come from [`test_case_ground_truth.md`](test_case_ground_truth.md), not from the package output. The observed columns are produced independently by the process-aware SSA pipeline. A period matches when the package estimate is within 15% of the expected value.

| Dataset | Expected Process | Produced Process | Expected Period | Produced Period | Comparison |
|---|---|---|---:|---:|---|
| coffee_prices | stochastic_persistence | stochastic_persistence | — | — | Matches |
| trimmed_biomass | deterministic_trend | deterministic_trend | — | — | Matches |
| monthly_car_sales | periodic | periodic | 12.00 | 12.00 | Matches |
| uci_air_quality_hourly_co | periodic | periodic | 24.00 | 23.58 | Matches |
| ticket_resolution_hourly_nyc311 | periodic | periodic | 24.00 | 24.03 | Matches |
| hyndman_arrivals_quarterly_japan | periodic | periodic | 4.00 | 4.00 | Matches |
| hyndman_goog_daily_close | stochastic_persistence | stochastic_persistence | — | — | Matches |
| hyndman_hyndsight_daily_pageviews | periodic | periodic | 7.00 | 7.02 | Matches |
| hyndman_sunspot_monthly_area | periodic | periodic | 132.00 | 131.46 | Matches |
| hyndman_usconsumption_quarterly_consumption | stationary_irregular | stationary_irregular | — | — | Matches |

## Indeterminate and unsuitable cases in this run

| Dataset | Full Process | Active Process | Full Suitability | Interpretation |
|---|---|---|---|---|
| coffee_prices | stochastic_persistence | stochastic_persistence | unsuitable | Stochastic persistence is consistent with a random walk, persistent AR process, or another stochastic trend. For a pure random walk, visual smoothing can create pareidolia—the tendency to see meaningful patterns in random/stochastic variation. Do not interpret smooth SSA level modes as deterministic trend or seasonality. This tool is not the right exploration choice for the level process. Investigate a random-walk, ARIMA/differenced, local-level, or state-space model. If that analysis produces a separately defined residual, innovation, or differenced series, it may be submitted as a new analysis only after it independently passes cadence and identifiability checks. |
| hyndman_goog_daily_close | stochastic_persistence | stochastic_persistence | unsuitable | Stochastic persistence is consistent with a random walk, persistent AR process, or another stochastic trend. For a pure random walk, visual smoothing can create pareidolia—the tendency to see meaningful patterns in random/stochastic variation. Do not interpret smooth SSA level modes as deterministic trend or seasonality. This tool is not the right exploration choice for the level process. Investigate a random-walk, ARIMA/differenced, local-level, or state-space model. If that analysis produces a separately defined residual, innovation, or differenced series, it may be submitted as a new analysis only after it independently passes cadence and identifiability checks. |
