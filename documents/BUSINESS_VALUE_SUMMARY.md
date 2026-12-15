# tseda: Business Value Summary

## The Problem It Addresses

Time-series analysis often begins with a repeated setup task: load and validate data, inspect its distribution and cadence, assess periodicity, choose decomposition parameters, run diagnostics, and record the result. Analysts can automate these steps with scripts, but the work is often split across notebooks and requires knowledge of SSA and its limitations.

`tseda` provides a consistent first-pass workflow for that work. It is an exploratory tool, not an automatic forecasting system or a substitute for domain judgment.

## What It Does

| Manual task | `tseda` capability |
|---|---|
| Inspect a new series | CSV loading, summary statistics, KDE, box plot, scatter view, ACF, and PACF |
| Assess whether deterministic decomposition is defensible | Process classification and suitability checks, including explicit stop conditions for diffuse noise and stochastic persistence |
| Choose an SSA window | Cadence-based defaults, configuration, automatic refinement, and manual override |
| Assess periodicity | Lomb-Scargle analysis, spectral evidence, cycle support, and verified SSA eigenpairs |
| Group and reconstruct SSA components | Suggested and manual Trend / Seasonality / Persistence / Noise groupings with reconstruction plots |
| Detect structural changes | PELT diagnostics for trend and residual variance, plus seasonal-amplitude and phase checks where applicable |
| Inspect residual behavior | Noise plots, Durbin-Watson diagnostics, and variance attribution |
| Review model complexity | AIC-by-rank diagnostics as one input to model-rank review |
| Record findings | Generated summaries, component exports, and versioned evidence records with optional KMDS persistence |

## Where It Can Save Time

The main benefit is reducing repeated setup rather than removing statistical analysis. A user can move from loading a series to an initial, reviewable decomposition through one UI or notebook workflow. The same configuration and core services are available in both interfaces.

This can reduce time spent on:

- rewriting common exploratory plots;
- choosing an initial SSA window for familiar cadences;
- locating and checking candidate periodic components;
- comparing reconstruction groups and residual diagnostics;
- producing a basic written summary and structured evidence record.

Actual time saved will depend on data quality, the analyst's familiarity with the dataset, and how much validation the analysis requires. Complex or ambiguous series still need expert review.

## Important Distinctions

### Classification before decomposition

`tseda` first asks whether deterministic SSA is suitable. Diffuse noise and stochastic persistence are explicit stopping outcomes. For example, a smooth-looking random walk is not presented as deterministic trend or seasonality.

### Segment-first analysis

The selected regime can be analyzed independently while the full series remains available as context. This helps avoid mixing different operating regimes, although segmentation and regime selection remain assumptions that should be reviewed.

### Periodic evidence is verified

A near-equal SSA pair is not accepted as seasonality solely because the eigenvalues are similar. The current workflow also considers fitted period, cadence, cycle count, spectral strength, persistence-null evidence, and interactions with trend components.

### Attribution uses more than one scale

`tseda` reports eigen-spectrum shares and observation-scale reconstruction diagnostics separately. These quantities answer different questions and should not be treated as interchangeable percentages.

## Typical Workflow

1. Load and validate a regularly sampled numeric series.
2. Review distributions, cadence, ACF/PACF, and periodic candidates.
3. Review process classification and the proposed analysis scope.
4. Accept or adjust an SSA window.
5. Review suggested component groups and apply analyst-approved groupings.
6. Inspect reconstruction quality, residual behavior, and change-point diagnostics.
7. Generate a summary, export components, or build a versioned evidence record.
8. Continue with deeper modeling when the exploratory evidence supports it.

The workflow can make a first pass faster, but the final grouping, interpretation, and downstream use still belong to the analyst.

## Useful Guardrails

- **Stochastic persistence**: Deterministic decomposition stops, with guidance toward differenced or stochastic models.
- **Insufficient history**: Short final regimes trigger explicit warnings and a documented look-back adjustment.
- **Weak periodic evidence**: Candidate periods can be rejected or left `unidentified` rather than forced into a seasonal label.
- **Residual checks**: Durbin-Watson and variance diagnostics expose limitations in a proposed reconstruction.
- **Visible assumptions**: Window selection, grouping, scope, configuration, and evidence provenance are retained in workflow metadata.
- **Explicit persistence**: Building an analysis does not silently modify a KMDS knowledge base; saving is a separate action.

These safeguards reduce specific failure modes. They do not guarantee that a decomposition is correct, that detected changes are causal, or that a selected model will forecast well.

## Where the Value Is Measurable

A team can evaluate `tseda` against its existing process by measuring:

- setup time from raw file to first reviewed analysis;
- number of manual plotting or parameter-selection steps removed;
- consistency of scope, grouping, and diagnostic outputs across analysts;
- proportion of analyses with reproducible configuration and recorded provenance;
- time spent revisiting undocumented exploratory work;
- downstream validation of decomposition decisions against domain knowledge and model performance.

A defensible ROI estimate should use the team's own baseline, sample sizes, loaded labor rate, and adoption level. Universal time-savings or payback claims are not included here because they have not been established by a controlled study.

## Practical Limitations

- The UI upload path is configured with a maximum row limit, currently 2,000 observations by default.
- The methods are intended for regularly sampled or appropriately represented series; irregular cadence needs separate care.
- SSA grouping remains sensitive to window choice and component interpretation.
- Change-point results are diagnostic, not causal findings, and can change with segmentation and penalties.
- AIC is a comparison criterion within the tested sequence, not proof that a decomposition is scientifically optimal.
- KMDS integration supports provenance and review; it does not replace model governance or data-quality controls.
- The package is useful for first-pass assessment and reproducible exploration, not as a complete production modeling platform.

## Validation Available in the Repository

The repository includes tests for core reconstruction behavior, process classification, window and cadence heuristics, periodic evidence, change-point logic, variance attribution, evidence capture, and representative benchmark datasets.

Installation and usage are documented in the project README and Sphinx documentation. Users should assess the package against their own data and operational requirements before relying on its outputs.