# tseda

<div align="center">
  <img src="assets/images/tseda_logo.png" alt="tseda logo" width="820">
</div>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12%2B-3776AB.svg">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green.svg">
  <img alt="Status" src="https://img.shields.io/badge/Status-Active-success.svg">
</p>

---

`tseda` is a Python package for analyst-guided time-series assessment,
decomposition, diagnostics, and audit-ready observation logging. It first
determines whether a series is suitable for deterministic SSA. If supported, it
then applies window selection, component grouping, and periodic verification to
produce a traceable trend/seasonality/noise analysis.

The package is intended for cold-start exploration, not automatic model building.
It explicitly stops deterministic decomposition for diffuse noise or stochastic
persistence and recommends a more appropriate stochastic/differenced approach.

## What it helps with

- classifying a series as [`noise`, `persistence`, `structure`, or `unidentified`](docs/reference/process_assessment.md);
- deciding whether deterministic SSA is suitable;
- identifying reproducible full-series and active-regime scopes;
- selecting an SSA window and verifying periodic component pairs;
- reporting residual-variance changes, diagnostics, and evidence.
- understanding operational data collection and signal interpretation in the broader workflow described in [docs/reference/operational_context.md](docs/reference/operational_context.md).

## Why it exists

The first question is not "which model should I fit?" but "is deterministic
decomposition defensible for this series?" `tseda` makes that assessment before
presenting SSA grouping controls.

### Key considerations

- `tseda` is an **exploratory** tool that provides a quick baseline for understanding a dataset's variance components and overall characteristics. It gives analysts a starting point for deeper tuning and refinement, helps modelers understand the variance structure before building a pipeline, and may be sufficient for quick operating-condition checks or a first-pass read of a series.
- The window size and other analysis parameters can be manually set by the expert user in the UI. All algorithmic parameters are configurable, and by inspecting the repository you can understand the specific methods used in the software and tune them for your context.
- The notebook API exposes the same process classification, grouping, diagnostics,
  and reporting workflow as the UI.

## How is it used?

`tseda` supports a three-step workflow:

1. initial assessment of the signal,
2. decomposition and grouping of the signal components,
3. validation and observation logging.

The package is designed to work both in a browser-based UI and in Python notebooks, with the same core workflow exposed in both environments.

### From raw series to reviewable analysis

A typical analysis moves from identifying meaningful segments, through decomposition and
grouping, to validation and recorded observations. The same workflow can be explored in
the UI or reproduced through the notebook API.

<p align="center">
  <img src="assets/images/tseda_workflow_walkthrough.png" alt="Three-step tseda workflow showing signal assessment, decomposition and grouping, and validation with observation logging" width="900">
</p>

This progression makes the analytical decisions visible: first define the regime being
studied, then identify its components, and finally check whether the result is
statistically reasonable and worth preserving.

### What happens to a series

Within that workflow, `tseda` performs a fast routing assessment before it
attributes components. Diffuse noise and affirmative stochastic persistence
are stopping outcomes; organized nonpersistent behavior is routed to downstream
SSA structure analysis.

```mermaid
flowchart TD
    A[Series + scope] --> B[Validate input and cadence]
    B --> C{Stage 1: organized SSA spectrum?}
    C -->|Diffuse| N[noise: stop deterministic decomposition]
    C -->|Organized| D[Stage 2: affirmative persistence evidence?]
    D -->|Yes| P[persistence: stop level decomposition]
    D -->|No| E[structure: continue to SSA grouping]
    B -->|Invalid or uncalibrated| U[unidentified]
    E --> G[Verify periods and group components downstream]
    G --> H[Residual diagnostics and final report]
```

See the [process assessment specification](docs/reference/process_assessment.md)
for the two-stage runtime boundary, caveats, and application-specific calibration
procedure.

## Method details

- [Process assessment specification](docs/reference/process_assessment.md)
  defines the fast spectral screen, affirmative persistence screen, downstream
  periodicity boundary, and four exhaustive outcomes.
- [Window selection](docs/reference/window_selection_algorithm.md) describes cadence-based SSA
  window initialization, candidate periods, and refinement.
- [Seasonality decomposition](docs/reference/seasonality_decomposition.md) describes
  how paired SSA modes, period evidence, cycle support, and independent spectral
  checks verify a seasonal component.

## Installation

```bash
python -m venv .venv
source .venv/bin/activate
pip install tseda
```

Then run:

```bash
tseda
```

## Quick start

```python
from tseda.notebook_api import NotebookThreeStepAPI, load_example_series

series = load_example_series("coffee_prices")
api = NotebookThreeStepAPI(series)

kde_fig = api.get_kde_plot(show_kde=True, bin_algorithm="scott")
acf_fig = api.get_acf_plot(lags=30)

process = api.get_process_analysis()
print(process["process_classification"])

if process["decomposition_suitability"]["status"] == "suitable":
    grouping, dw_ok = api.suggest_grouping_with_window_autotune()
    recon_fig = api.get_reconstruction_plot()
    metadata = api.get_reconstruction_metadata()
else:
    print(process["decomposition_suitability"]["reason"])

summary = api.generate_observation_text()

# Build a versioned, machine-readable record without saving it.
record = api.build_evidence_record(
    dataset_name="coffee_prices",
    analyst_note="Reviewed for forecasting suitability.",
)
assert api.validate_evidence_record(record) == []
result = api.save_evidence_record("analysis_kb.rdf", record=record)
print(result["run_id"])
```

The notebook API also supports an explicit analysis scope. Full-series mode is
the default and processes the original series as one target without running
change-point segmentation:

```python
full_api = NotebookThreeStepAPI(series, analysis_mode="full_series")

regime_api = NotebookThreeStepAPI(
    series,
    analysis_mode="active_regime",  # analyzes the final PELT-detected regime
)
regime_api.set_analysis_mode("full_series")  # switch without reloading data
```

The Dash **Analysis scope** selector exposes the same choice. Selecting **Full
series** bypasses PELT, disables regime-only controls, and sends the complete
series through the decomposition workflow. The active-regime options retain the
existing short-tail adjustment and warning behavior.

For a stochastic-persistence result, `tseda` stops deterministic SSA exploration.
This guardrail matters because visual smoothing of a pure random walk can create
pareidolia: apparent trends or cycles that are not deterministic structure. The
recommended next step is a random-walk, ARIMA/differenced, local-level, or
state-space model; any residual or innovation series is a separate new analysis.

Evidence capture is explicit: running an analysis does not modify a KMDS
knowledge base. The UI and notebook API build the same schema-versioned record
containing input validation, configuration, segmentation, process evidence, the
decision, reconstruction diagnostics, analyst context, recommendations, warnings,
and software provenance. Analyst edits remain separate from generated narrative
text.

## UI Example Illustrations

For examples of using tseda with the UI, please see the following links:

- [Coffee prices example](docs/examples/coffee_example.md)
- [Car sales example](docs/examples/car_sales_example.md)
- [Biomass power generation example](docs/examples/biomass_power_gen_example.md)
- [White noise example](docs/examples/white_noise_example.md)

## Testing

Testing covers heterogeneous real-world and benchmark conditions with explicit
full-series and active-regime process classifications. The suite reports the
four outcomes `noise`, `persistence`, `structure`, and `unidentified`, with
legacy detail retained as metadata for trend, periodic, and persistence subtype
interpretation. Durbin-Watson is reported as a residual diagnostic and boundary
distance, not used to force a semantic decomposition. Benchmark reports are
publication artifacts generated explicitly through the report command; they are
not part of the normal package test suite.

Classifier operating characteristics are estimated separately from normal
package tests using a representative simulation mix with known process labels.
The mix can include noise, weak and strong trends, periodic and late-periodic
structure, persistent AR, and random-walk processes. Reported false-positive and
power estimates apply to that mix; applications with a different input
population should recalibrate against representative domain data.

[Cross-method validation](docs/reference/comparison_validation_similar_methods.md)
checks whether accepted downstream SSA reconstructions broadly agree with STL or
MSTL after the known period is supplied. It evaluates reconstruction quality,
not the basic process-routing decision.

## More information

- [about_tseda.md](docs/product/about_tseda.md) — fuller product overview and narrative explanation
- [process_assessment.md](docs/reference/process_assessment.md) — canonical two-stage process assessment, power, and calibration specification
- [window_selection_algorithm.md](docs/reference/window_selection_algorithm.md) — SSA window initialization and refinement
- [seasonality_decomposition.md](docs/reference/seasonality_decomposition.md) — periodic-pair verification and seasonal reconstruction
- [coffee_example.md](docs/examples/coffee_example.md) — worked coffee-prices example showing the segment-first workflow, preliminary diagnostics, and final-segment adjustment
- [car_sales_example.md](docs/examples/car_sales_example.md) — monthly trend-plus-seasonality example with a verified 12-month cycle and an underpowered final regime
- [biomass_power_gen_example.md](docs/examples/biomass_power_gen_example.md) — renewable generation example highlighting non-seasonal trend-driven change
- [PRODUCT.md](docs/product/PRODUCT.md) — product and user-value context
- [ARCHITECTURE.md](docs/product/ARCHITECTURE.md) — system architecture
- [tutorial.md](docs/source/tutorial.md) — guided walkthroughs
- [user_guide.md](docs/guides/user_guide.md) — detailed usage guidance

## Agent and repository context

Agent discovery context is kept in [AGENTS.md](AGENTS.md), `.github/copilot-instructions.md`, `.github/agents/`, and `.agents/skills/`. Native `.claude/` and `.codex/` configuration adapters remain where their tools expect them.
