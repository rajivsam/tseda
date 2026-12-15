# tseda Copilot Initialization

This repository implements `tseda` 5.1.0, a Python package for analyst-guided time-series assessment, SSA decomposition, diagnostics, and evidence capture. It supports both a notebook API and a Dash UI.

## Primary context

Read the repository documents before changing behavior:

- [README.md](../README.md) — package workflow and public behavior
- [process_assessment.md](process_assessment.md) — current two-stage process classifier
- [ARCHITECTURE.md](ARCHITECTURE.md) — architecture and ownership boundaries
- [PRODUCT.md](PRODUCT.md) — intended user value
- [CONTRIBUTING.md](CONTRIBUTING.md) — contribution and validation conventions
- [.github/copilot-instructions.md](../.github/copilot-instructions.md) — repository-specific agent guidance

## Current process assessment

Process assessment is a fast exploratory route, not a proof of a particular trend or periodic data-generating process.

The authoritative outcomes are:

- `noise`: Stage 1 confirms diffuse SSA behavior with corroborating noise evidence. Noise blocks persistence and structure.
- `persistence`: the noise test fails and the organized spectrum has affirmative stochastic-persistence evidence. Persistence blocks noise and weak structure.
- `structure`: Stage 1 is not diffuse noise, persistence is not affirmed, and the input diagnostics are valid. Weak trend, weak periodicity, variance shifts, and irregular organization pass through as structure.
- `unidentified`: input or diagnostics are invalid, unavailable, or outside the calibrated range.

Runtime classification is deliberately limited to approximately $O(NL^2)$ work:

1. Stage 1 runs the diffuse-noise test first. It requires corroborating evidence for low leading concentration, rough leading EOF, low lag-one autocorrelation, weak trend fit, stationary level/difference behavior, and no strong periodic or split-half variance structure.
2. Stage 2 runs only after noise is rejected. It evaluates the differenced spectrum and cheap diagnostics: differenced concentration, lag-one autocorrelation, level/trend/differenced ADF, and KPSS.
3. Persistence requires affirmative configured persistence evidence. Otherwise valid organized series route to `structure`; weak structure is a fallback, not a noise or persistence rejection criterion.
4. The final route is emitted without runtime Monte Carlo, rolling-origin forecasting, nonlinear trend fitting, periodic candidate reconstruction, or overlapping chunk aggregation.

See [process_assessment.md](process_assessment.md) for the exact evidence and routing contract.

Periodicity is downstream. A basic process result must not verify periods or populate periodic grouping merely because the series is called `structure`. When grouping or period reporting is requested, the caller must explicitly use periodic verification. The downstream verifier applies the configured minimum complete-cycle rule, currently under `process_periodicity.min_complete_cycles`.

A `structure` label means only:

> The spectrum is organized and the calibrated Stage 2 rule did not affirm stochastic persistence.

Do not describe this as proof of a deterministic trend or periodic component. Downstream SSA grouping determines retained Trend, Seasonality, and Noise groups separately.

## Separation of concerns

Keep these outputs distinct:

- process outcome: `noise`, `persistence`, `structure`, or `unidentified`;
- decomposition suitability;
- verified periodic components;
- automatic grouping success;
- reconstruction and residual quality;
- evidence decision state: `proceed`, `stop`, `qualify`, or `failure`.

A suitable process route can still fail downstream grouping or reconstruction. Do not combine those outcomes in one unqualified metric.

## Package map

- Main package: [src/tseda/](../src/tseda/)
- Process classifier: [src/tseda/decomposition/process_diagnostics.py](../src/tseda/decomposition/process_diagnostics.py)
- SSA grouping and downstream periodic verification: [src/tseda/decomposition/ssa_decomposition.py](../src/tseda/decomposition/ssa_decomposition.py)
- Notebook workflow: [src/tseda/notebook_api.py](../src/tseda/notebook_api.py)
- Shared evidence model: [src/tseda/evidence_capture.py](../src/tseda/evidence_capture.py)
- KMDS persistence: [src/tseda/data_writers/kmds_writer.py](../src/tseda/data_writers/kmds_writer.py)
- KMDS compatibility: [src/tseda/dataloader/kmds_data_loader.py](../src/tseda/dataloader/kmds_data_loader.py)
- Dash entrypoint: [src/tseda/user_interface/ts_analyze_ui.py](../src/tseda/user_interface/ts_analyze_ui.py)
- Configuration: [src/tseda/config/tseda_config.yaml](../src/tseda/config/tseda_config.yaml)
- Package tests: [tests/](../tests/)
- Separate publication simulation runner: [experiments/run_simulation_study.py](../experiments/run_simulation_study.py)

## Working conventions

- Use `PYTHONPATH=src` for local Python commands and tests.
- Keep edits inside the repository unless explicitly requested.
- Keep thresholds and heuristic settings in YAML.
- Preserve UI/notebook parity and the shared evidence schema.
- Add focused package tests under [tests/](../tests/) for production behavior.
- Keep deterministic hand-picked classifier tests in `tests/test_process_diagnostics.py` for fixed-seed noise, persistence, weak trend, weak periodicity, and variance-shift routing.
- Do not add inline simulation workloads, Monte Carlo studies, or publication benchmarks to the normal pytest suite.
- Simulation and publication benchmark checks are separate workflows and may use the `publication` pytest marker or the standalone simulation runner.
- Treat process assessment, grouping, and reconstruction as separate contracts when changing tests or metrics.

## Testing

Normal package validation:

```bash
PYTHONPATH=src pytest -q -m 'not publication'
```

Focused validation:

```bash
PYTHONPATH=src pytest -q tests/test_process_diagnostics.py
PYTHONPATH=src pytest -q tests/test_notebook_api.py
PYTHONPATH=src pytest -q tests/test_evidence_capture.py
PYTHONPATH=src pytest -q tests/test_ssa_decomposition.py
```

Do not run `experiments/run_simulation_study.py` as part of normal package tests. Run it explicitly for publication or calibration work and keep its results separate from package-test pass/fail status.

## Release and version checks

The release version is 5.1.0. Keep these values synchronized whenever releasing:

- `pyproject.toml` project version: `5.1.0`
- `src/tseda/__init__.py` package `__version__`: `5.1.0`

Before publishing:

```bash
PYTHONPATH=src pytest -q -m 'not publication'
python -m build
twine check dist/*
PYTHONPATH=src sphinx-build -W -b html documents/docs/source /tmp/tseda-docs
```

The `dist/` directory must contain only the intended release artifacts. Run the wheel smoke test after building to verify packaged version, configuration, and example data imports. All package subdirectories containing Python modules must have `__init__.py` so they are included in the wheel.

## Evidence capture

The evidence schema is versioned independently from the package version. Records include input validation, configuration, segmentation, process assessment, decision state, downstream decomposition evidence, analyst context, recommendations, warnings, and provenance.

Decision states are exactly `proceed`, `stop`, `qualify`, or `failure`. Invalid input produces a failure record without a process classification. Dash and notebook capture must use the same builder and validation path.

KMDS writes are explicit and atomic. The writer preserves existing plain-text findings as `legacy_unstructured` during compatibility load/export and must not persist credentials, local paths, tokens, or raw secrets.

## Calibration guidance

Grounding simulations evaluate classifier power and false-positive rates; they are not runtime steps. Report Stage 1 retention, Stage 2 conditional rates, end-to-end pipeline rates, uncertainty intervals, and application-specific class prevalence. Results from one process mix are not universal and should not be represented as such.

## Ready status

The repository is initialized with the 5.1.0 process-assessment contract: dedicated diffuse-noise evidence, affirmative stochastic-persistence evidence, structure fallback, and separate package versus publication-simulation testing.

Status: standing by.
