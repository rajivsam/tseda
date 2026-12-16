# tseda Agent Instructions

This repository is `tseda` 5.1.0, a Python package for process assessment, SSA decomposition, diagnostics, and evidence capture.

Use the repository documents as primary context:

- `README.md` — package purpose and public workflow.
- `docs/product/PRODUCT.md` — product value and current scope.
- `docs/product/ARCHITECTURE.md` — architecture and module ownership.
- `docs/guides/CONTRIBUTING.md` — validation and contribution conventions.
- `docs/reference/process_assessment.md` — authoritative process-routing contract.
- `docs/reference/window_selection_algorithm.md` — window-selection behavior.
- `docs/reference/seasonality_decomposition.md` — seasonal-component verification.

## Agent behavior

- Prefer `PYTHONPATH=src` for local tests and imports.
- Do not modify files outside the repository root unless explicitly asked.
- Use the existing `src/tseda` package structure and follow repository module boundaries.
- Add focused tests under `tests/` for changed behavior.
- Keep thresholds in `src/tseda/config/tseda_config.yaml`, not Python literals.
- Preserve UI/notebook parity, separate process state from decomposition suitability, and keep periodic verification downstream.

## Process contract

The authoritative outcomes are `noise`, `persistence`, `structure`, and `unidentified`:

1. Stage 1 uses corroborating diffuse-noise evidence before process routing.
2. A noise route blocks persistence and deterministic SSA grouping.
3. If noise is rejected, Stage 2 affirms stochastic persistence only with configured evidence.
4. Persistence blocks weak structure and stops deterministic level decomposition.
5. Valid organized, nonpersistent series route to `structure`; weak structure flows through.
6. Invalid or uncalibrated input routes to `unidentified`.

Periodicity, grouping, reconstruction success, and evidence decision state are separate contracts.
