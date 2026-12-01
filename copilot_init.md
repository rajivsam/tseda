# tseda Copilot Initialization

This repository implements `tseda`, a Python package for analyst-guided time series decomposition, diagnostics, and signal validation. It combines a notebook API, a Dash UI, and configuration-driven heuristics for segment-aware analysis.

## Project context

A useful framing for the repo is that `tseda` is an aid for the cold-start problem in time-series analysis: when an analyst is faced with a new or unfamiliar series, the first challenge is deciding where to begin, which regime to inspect, what window to use, and which components are trustworthy enough to build upon. `tseda` helps reduce that startup burden by guiding the analyst through a structured decomposition workflow.

Use these files as the primary sources of project context before making changes:

- [README.md](README.md) — package overview, installation, and quick-start usage
- [documents/PRODUCT.md](documents/PRODUCT.md) — product goals and value proposition
- [documents/ARCHITECTURE.md](documents/ARCHITECTURE.md) — system architecture and design principles
- [documents/CONTRIBUTING.md](documents/CONTRIBUTING.md) — contributor workflow and expectations
- [.github/copilot-instructions.md](.github/copilot-instructions.md) — repo-specific AI guidance

## Working conventions

- Run Python commands with `PYTHONPATH=src` when working from the repo root.
- Keep edits within the repository root unless the user explicitly requests otherwise.
- Follow the existing `src/tseda` package layout instead of creating ad hoc modules.
- Add or update tests under [tests/](tests/) when behavior changes.
- Treat threshold and heuristic settings in [src/tseda/config/tseda_config.yaml](src/tseda/config/tseda_config.yaml) as the configuration source of truth.

## Package map

- Main package: [src/tseda/](src/tseda/)
- Notebook workflow: [src/tseda/notebook_api.py](src/tseda/notebook_api.py)
- Evidence record construction and validation: [src/tseda/evidence_capture.py](src/tseda/evidence_capture.py)
- KMDS persistence adapter: [src/tseda/data_writers/kmds_writer.py](src/tseda/data_writers/kmds_writer.py)
- KMDS read/export compatibility: [src/tseda/dataloader/kmds_data_loader.py](src/tseda/dataloader/kmds_data_loader.py)
- UI entrypoint: [src/tseda/user_interface/ts_analyze_ui.py](src/tseda/user_interface/ts_analyze_ui.py)
- Documentation: [docs/](docs/) and [documents/](documents/)
- Tests: [tests/](tests/)

## Typical validation commands

```bash
PYTHONPATH=src pytest -q
```

For narrower validation:

```bash
PYTHONPATH=src pytest tests/test_notebook_api.py -q
PYTHONPATH=src pytest tests/test_ssa_decomposition.py -q
PYTHONPATH=src pytest tests/test_evidence_capture.py -q
PYTHONPATH=src pytest tests/test_comprehensive_dataset.py -q
```

## Design principles

- UI and notebook parity: features should be available in both the Dash UI and Python API.
- Configuration-first behavior: heuristic thresholds live in YAML, not hard-coded.
- Segment-aware analysis: the selected regime is the analytical target while the full series remains context.
- Separation of concerns: UI wiring stays separate from decomposition and diagnostics logic.
- Test-backed change requests: prefer small, validated updates aligned with existing architecture.
- Explicit evidence capture: analyses must not silently mutate KMDS; the analyst must request a save.
- Shared evidence model: Dash and notebook workflows must use the same schema builder and validation path.
- Atomic audit writes: KMDS updates must preserve the previous knowledge base if persistence fails.
- Privacy-safe provenance: evidence records must not store local paths, credentials, tokens, or raw secrets.

## Evidence-capture interfaces

The canonical evidence schema is versioned independently of the package version.
Each record includes input validation, effective configuration, segmentation,
process assessment, decision state, decomposition evidence, analyst context,
recommendations, warnings/errors, and software provenance.

Notebook callers use:

- `NotebookThreeStepAPI.build_evidence_record(...)`
- `NotebookThreeStepAPI.validate_evidence_record(...)`
- `NotebookThreeStepAPI.serialize_evidence_record(...)`
- `NotebookThreeStepAPI.save_evidence_record(...)`

Decision states are exactly `proceed`, `stop`, `qualify`, or `failure`. Invalid
input must produce a failure record and must not include a process
classification. Dash capture is implemented through the same builder and
KMDS adapter so equivalent in-memory states produce equivalent structured
payloads.

The KMDS writer stores the canonical JSON in an exploratory observation's
`finding` field and preserves existing plain-text findings as
`legacy_unstructured` during load/export.

## Implementation guidance

Use the repository docs as the primary context before editing code. Prefer a minimal, test-backed change that follows the package's existing interface and modular boundaries. Evidence-related changes must cover the benchmark and simulation paths, not only isolated unit fixtures.

## Ready status

This initialization file is ready for the next session. The repo is prepared to continue work in a focused, repo-aware manner.

Status: standing by.
