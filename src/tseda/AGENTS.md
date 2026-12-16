# Agent Instructions

This project uses **bd** (beads) for issue tracking. Run `bd prime` for full workflow context.

Repository version: **5.1.0**.

Authoritative process contract:

- `noise`: diffuse SSA noise evidence blocks persistence and structure routing.
- `persistence`: affirmative stochastic-persistence evidence blocks deterministic decomposition and weak structure.
- `structure`: valid organized, nonpersistent evidence is the fallback, including weak trend and periodic structure.
- `unidentified`: input or diagnostics are invalid or outside calibration.

Process assessment, decomposition suitability, verified periodic components, grouping success, reconstruction quality, and evidence decision state remain separate contracts.

> **Architecture in one line:** Issues live in a local Dolt database
> (`.beads/dolt/`); cross-machine sync uses `bd dolt push/pull` (a
> git-compatible protocol), stored under `refs/dolt/data` on your git
> remote — separate from `refs/heads/*` where your code lives.
> `.beads/issues.jsonl` is a passive export, not the wire protocol.
>
> See [SYNC_CONCEPTS.md](https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md)
> for the one-screen overview and anti-patterns (don't treat JSONL as the
> source of truth; don't `bd import` during normal operation; don't
> reach for third-party Dolt hosting before trying the default).
>
> ## Quick Reference
>
> ```bash
> bd ready              # Find available work
> bd show <id>          # View issue details
> bd update <id> --claim  # Claim work atomically
> bd close <id>         # Complete work
> bd dolt push          # Push beads data to remote
> ```
>
> ## Non-Interactive Shell Commands
>
> **ALWAYS use non-interactive flags** with file operations to avoid hanging on confirmation prompts.
>
> Shell commands like `cp`, `mv`, and `rm` may be aliased to include `-i` (interactive
> mode) on some systems, causing the agent to hang indefinitely waiting for y/n input.
>
> **Use these forms instead:**
> ```bash
> # Force overwrite without prompting
> cp -f source dest           # NOT: cp source dest
> mv -f source dest           # NOT: mv source dest
> rm -f file                  # NOT: rm file
>
> # For recursive operations
> rm -rf directory            # NOT: rm -r directory
> cp -rf source dest          # NOT: cp -r source dest
> ```
>
> **Other commands that may prompt:**
> - `scp` - use `-o BatchMode=yes` for non-interactive
> - `ssh` - use `-o BatchMode=yes` to fail instead of prompting
> - `apt-get` - use `-y` flag
> - `brew` - use `HOMEBREW_NO_AUTO_UPDATE=1` env var
>
> <!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:970c3bf2 -->
> ## Beads Issue Tracker
>
> This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.
>
> ### Quick Reference
>
> ```bash
> bd ready              # Find available work
> bd show <id>          # View issue details
> bd update <id> --claim  # Claim work
> bd close <id>          # Complete work
> ```
>
> ### Rules
>
> - Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
> - Run `bd prime` for detailed command reference and session close protocol
> - Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files
>
> **Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md for details and anti-patterns.
>
> ## Agent Context Profiles
>
> The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.
>
> - **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
> - **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
> - **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.
>
> ## Session Completion
>
> This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.
>
> 1. **File issues for remaining work** - Create beads for anything that needs follow-up
> 2. **Run quality gates** (if code changed) - Tests, linters, builds
> 3. **Update issue status** - Close finished work, update in-progress items
> 4. **Handle git/sync by active profile**:
>    ```bash
>    # Conservative/minimal/default: report status and proposed commands; wait for approval.
>    git status
>
>    # Team-maintainer opt-in only, unless current instructions forbid it:
>    git pull --rebase
>    bd dolt push
>    git push
>    git status
>    ```
> 5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step
>
> **Critical rules:**
> - Explicit user or orchestrator instructions override this Beads block.
> - Do not commit or push without clear authority from the active profile or the current user request.
> - If a required sync or push is blocked, stop and report the exact command and error.
> <!-- END BEADS INTEGRATION -->
>
> <!-- BEGIN BEADS CODEX SETUP: generated by bd setup codex -->
> ## Beads Issue Tracker
>
> Use Beads (`bd`) for durable task tracking in repositories that include it. Use the `beads` skill at `.agents/skills/beads/SKILL.md` (project install) or `~/.agents/skills/beads/SKILL.md` (global install) for Beads workflow guidance, then use the `bd` CLI for issue operations.
>
> ### Quick Reference
>
> ```bash
> bd ready                # Find available work
> bd show <id>            # View issue details
> bd update <id> --claim  # Claim work
> bd close <id>           # Complete work
> bd prime                # Refresh Beads context
> ```
>
> ### Rules
>
> - Use `bd` for all task tracking; do not create markdown TODO lists.
> - Run `bd prime` when Beads context is missing or stale. Codex 0.129.0+ can load Beads context automatically through native hooks; use `/hooks` to inspect or toggle them.
> - Keep persistent project memory in Beads via `bd remember`; do not create ad hoc memory files.
>
> **Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md for details and anti-patterns.
> <!-- END BEADS CODEX SETUP -->
>
>
> ## Package and feature guidance
>
> This repository implements a time series analysis package with both a notebook-oriented Python API and an interactive Dash UI. Use the sections below when adding a new feature.
>
> ### Core package interfaces
>
> Primary package exports are defined in `src/tseda/__init__.py`.
> The key public objects available to package consumers are:
>
> - `NotebookThreeStepAPI` — main notebook workflow wrapper.
> - `SuitabilityResult` — dataset suitability check result.
> - `load_series_from_csv` — helper that loads a timestamp-indexed numeric series from CSV.
> - `load_example_series` — helper that loads example CSV data from the repository.
> - `list_example_datasets` — registry helper for built-in example dataset names.
> - `AVAILABLE_BIN_ALGORITHMS` — supported histogram/binning algorithms for KDE plots.
>
> ### Notebook API surface
>
> The notebook API is implemented in `src/tseda/notebook_api.py` and mirrors the three-step UI workflow.
> Important developer-facing methods include:
>
> - `NotebookThreeStepAPI(series, window=None, apply_window_refinement=True)`
> - `get_window()` / `set_window(window, apply_window_refinement=False)`
> - `suggest_grouping(grouping_config=None)`
> - `suggest_grouping_with_window_autotune(doubling_factor=2, max_window=None)`
> - `get_grouping()` / `set_grouping(grouping)`
> - `get_grouping_heuristic_configuration()`
> - `get_suitability_result()`
> - `get_kde_plot(show_kde=True, bin_algorithm="scott")`
> - `get_box_plot()` / `get_scatter_plot()` / `get_acf_plot()` / `get_pacf_plot()`
> - `get_reconstruction_plot()` / `get_eigen_plot()` / `get_change_point_plot()` / `get_loess_plot()`
> - `get_variance_explained_plot()`
> - `generate_observation_text()`
> - `export_components_dataframe()`
>
> The notebook API also includes CSV and example-data helpers:
>
> - `load_series_from_csv(csv_path, timestamp_col=0, value_col=1, **read_csv_kwargs)`
> - `load_example_series(dataset_name, workspace_root=None, timestamp_col=0, value_col=1)`
>
> ### UI entrypoints and organization
>
> The Dash app entrypoint is `src/tseda/user_interface/ts_analyze_ui.py`.
> The `tseda` console script is registered in `pyproject.toml` and points to `tseda.user_interface.ts_analyze_ui:main`.
>
> UI responsibilities are split into:
>
> - `src/tseda/user_interface/initial_assessment.py` / `initial_assessment_layout.py` — initial screening step and upload flow,
> - `src/tseda/user_interface/analysis.py` — layout and figure helpers for the decomposition step,
> - `src/tseda/user_interface/components/` — reusable Dash layout components for assessment and decomposition,
> - `src/tseda/user_interface/callback_services.py` — pure callback business logic and validation,
> - `src/tseda/user_interface/kmds_capture.py` — KMDS metadata persistence capture flows.
>
> ### Configuration and design philosophy
>
> Configuration is centralized in `src/tseda/config/tseda_config.yaml` and loaded by `src/tseda/config/config_loader.py`.
> Key config categories include:
>
> - `window_selection` — cadence-to-window defaults for hourly/daily/weekly/monthly/quarterly series,
> - `grouping_heuristic` — eigenvalue knee selection, variance threshold fallback, pair similarity tolerance, and signal/noise pool limits,
> - `noise_validation` — Durbin-Watson acceptance range for residual noise,
> - `window_refinement` — eigen-spectrum tail-spread threshold for reassigned SSA windows,
> - `seasonality_heuristic` — how many leading eigenvalues to inspect for seasonal pairing,
> - `periodicity` — FFT/Lomb-Scargle frequency search bounds,
> - `loess` — smoothing fraction range and slider defaults,
> - `change_point_detection` — PELT model and penalty multiplier,
> - `suitability_check` — top-k variance concentration gating.
>
> Design principles to preserve when extending the package:
>
> - UI and notebook parity: features available in the Dash UI should also be exposed in Python.
> - Configuration-first behavior: algorithm thresholds belong in YAML, not hard-coded source.
> - Explicit decomposition controls: treat window size and grouping as first-class inputs.
> - Composable feature calls: keep plotting, diagnostics, decomposition, and reporting separate.
> - Separation of wiring and business logic: keep UI callback wiring in `user_interface` and computational logic in `decomposition`, `series_stats`, `visualization`, and `periodicity`.
>
> ### Documentation and user guides
>
> The repository includes both user-facing docs and developer-facing references.
> Important documentation sources:
>
> - `README.md` — high-level project summary and package purpose.
> - `docs/source/overview.rst` — package overview, SSA-first motivation, and design philosophy.
> - `docs/source/workflow.rst` — detailed three-phase workflow, window selection logic, component grouping algorithm, and observation logging.
> - `docs/source/index.rst` — documentation landing page and API quick links.
> - `docs/source/api/modules` — generated API documentation for Python modules.
>
> Additional context is available in `docs/`, including `docs/product/PRODUCT.md` and `docs/product/ARCHITECTURE.md`.
>
> ### Test suite organization
>
> The test suite uses `pytest` and is organized by feature area.
> Key test modules include:
>
> - `tests/test_notebook_api.py` — notebook workflow state, grouping configuration overrides, auto-tune behavior, and report text generation.
> - `tests/test_ssa_decomposition.py` — low-level decomposition logic and reconstruction behavior.
> - `tests/test_ssa_result_summary.py` — summary diagnostics and narrative report generation.
> - `tests/test_change_point_estimator.py` — change-point detection and PELT wrapper logic.
> - `tests/test_sampling_prop.py` — cadence inference and window mapping.
> - `tests/test_fft_analyzer.py` — periodicity and frequency analysis utilities.
> - `tests/test_autocorrelation_vis.py` — ACF/PACF and autocorrelation visual diagnostics.
> - `tests/test_series_histogram_visualizer.py` / `tests/test_series_kde_visualizer.py` — distribution visualization.
> - `tests/test_ts_analyze_ui.py` — UI entrypoint and callback wiring behavior.
> - `tests/test_comprehensive_dataset.py` — end-to-end integration over real example datasets.
>
> Development dependencies are declared in `pyproject.toml` under `[project.optional-dependencies].dev`.
>
> ### Adding a new feature
>
> A new feature should generally follow these steps:
>
> 1. Identify the correct source layer (`decomposition`, `series_stats`, `visualization`, `user_interface`, `config`, or `notebook_api`).
> 2. Add or extend configuration in `src/tseda/config/tseda_config.yaml` if the feature has tunable thresholds or limits.
> 3. Expose the feature in `src/tseda/notebook_api.py` if it belongs in the notebook workflow.
> 4. Add UI wiring in `src/tseda/user_interface/` only if the feature requires interactive visualization or user controls.
> 5. Add unit tests in `tests/` for both logic and public API behavior.
> 6. Update docs in `README.md`, `docs/source/overview.rst`, or `docs/source/workflow.rst` as appropriate for user guidance.
>
> Use existing features and tests as the pattern for consistency and interface parity.
