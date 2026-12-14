# Synthetic Data Studies of `tseda`

## Purpose

Synthetic studies are used to establish where `tseda` is reliable, where its
interpretation becomes ambiguous, and which failure modes require analyst
intervention. They complement tests on observational data by providing a known
data-generating process (DGP). A disagreement with the ground truth can
therefore be attributed to the method rather than to uncertainty about the
underlying process.

The purpose is not to rank `tseda` against alternative smoothers or
decomposition libraries. It is to ask whether an analyst-guided workflow can
recognize the process before making a semantic interpretation. In particular,
the study distinguishes among stochastic persistence, deterministic trend,
stable periodicity, local or terminal periodicity, and a change in residual
variance.

The results should be interpreted as an operating-characteristics study.
They identify cases in which a process claim is well supported and cases in
which the output should be treated as a prompt for further analysis rather
than as a final conclusion.

## Experimental setup

### Factorial design

The original 6,000-cell baseline remains a signal-bearing and AR(1) operating-characteristics study. The revised boundary design also includes random walks, drifted random walks, and trend-only series. The complete revised design contains 9,000 independent synthetic series:

- 200 replications per experimental cell;
- sample lengths \(N \in \{60, 150, 400\}\);
- signal-to-noise ratios \(SNR \in \{2, 5, 10\}\) for signal-bearing cases;
- a stationary AR(1) null control without an SNR factor.

Noise is additive Gaussian noise. For a deterministic signal \(s_t\), its
standard deviation is used to define the noise standard deviation as

\[
\sigma_\epsilon = \frac{\operatorname{sd}(s_t)}{\sqrt{SNR}}.
\]

Thus, larger SNR values represent cleaner data.

### Noise profile

The study uses distinct noise settings. The stationary AR(1) and random-walk
nulls are stochastic low-frequency processes, whereas the signal-bearing DGPs
use white Gaussian noise added to deterministic trend and seasonal structure.
The variance-shift case preserves white-noise generation but changes its scale
at the midpoint.

This distinction is important. White noise is relatively easy to separate
from a smooth trend or a recurring cycle. Persistent low-frequency noise has a
shape and spectrum more similar to those of a deterministic trend, and it can
also produce isolated low-frequency spectral maxima. It is therefore expected
to challenge both semantic trend assignment and false-period rejection.
Observations about trend or seasonality should be interpreted in light of this
noise profile rather than as failures that are independent of the data's
spectral structure.

The following DGPs are included.

| Ground truth | Construction | Intended distinction |
|---|---|---|
| Stationary AR(1) | \(x_t=0.8x_{t-1}+\epsilon_t\) | Stochastic persistence must not be interpreted as deterministic trend or seasonality. |
| Random walk | \(x_t=x_{t-1}+\epsilon_t\) | Stochastic low-frequency variation must not become deterministic trend or periodicity. |
| Drifted random walk | \(x_t=x_{t-1}+0.1+\epsilon_t\) | Drift must not be mistaken for an independently supported deterministic trend. |
| Trend only | Logistic trend with no seasonal component | Trend recovery must remain distinct from false periodicity recovery. |
| Trend plus stable seasonality | Logistic trend plus a period-7 sine wave | Stable global periodicity and a separate deterministic trend should both be retained. |
| Short terminal regime | Logistic trend throughout, with a period-4 cycle only in the final 35% of observations | Recent local structure should not be forced onto the full history. |
| Residual-variance shift | Stable logistic trend and period-7 seasonality, with the residual-noise scale doubling at the midpoint | A variance change should be localized without treating it as a change in trend or seasonality. |

In the revised full design, each null process contributes 600 cells, and each
of the four signal-bearing DGPs contributes 1,800 cells. The 9,000-cell total
is the revised boundary-characteristics design, not a claim that the 6,000-cell
historical baseline has already been rerun under every new case.

### White-noise negative control

A separate single-shot `white_noise_data` control validates the stopping
workflow for diffuse i.i.d. Gaussian noise. It is not a fifth DGP and is outside
the 6,000-cell replicated factorial baseline; no replications, SNR levels, or
factorial cells are added for this case.

The checksummed 720-observation hourly artifact was generated with the
`np.random.normal(loc=0, scale=1, size=720)` specification and has SHA-256
`4a37f8baff61b44fac3b03722b89fbe9c23007d5fb1a3b6bd43e59165e8e90b6`.
It is reproducible with:

```bash
PYTHONPATH=src pytest tests/test_comprehensive_dataset.py::test_white_noise_negative_control -q
```

| Field | Result |
|---|---|
| Process classification | `diffuse_noise` |
| Suitability | Rejected: `diffuse_eigen_spectrum` |
| Retained trend | None |
| Retained seasonality | None |
| Verified periods | None |
| Interpreted signal explained variance | None |
| Recommendation | Use a noise-oriented, stochastic, count, anomaly, or domain-specific model as appropriate |

This is a successful package guardrail result: `tseda` stops instead of
constructing an interpretable deterministic decomposition from diffuse noise.
The structured result is stored in
`data/comprehensive_test/white_noise_control_results.json`. It is one tested
example, not a population-level false-decomposition rate or confidence
statement about white-noise behavior.

### Recorded outcomes

For each series, the experiment records:

- whether the series passes the suitability check;
- whether a periodic component is verified;
- whether grouping assigns a `Trend` or `Seasonality` component;
- component recovery error, expressed as standardized RMSE;
- the Durbin-Watson (DW) statistic of the accepted residual;
- whether DW is in the reference interval \([1.5,2.5]\);
- for the variance-shift DGP, whether a change point is found within 10% of the
  series length from the true midpoint, its localization error, and the number
  of reported markers.

Process classification and component grouping are reported separately. A
`Trend` label is a semantic claim about the reconstruction and is not, by
itself, proof that the input contains a deterministic trend. Similarly, a
suitable reconstruction is not necessarily a correct process diagnosis.

### Interpretation of the residual diagnostic

DW is a conditional diagnostic. It is calculated only after `tseda` accepts a
series and produces a residual. It cannot validate a process label on its own.
A reconstruction can leave nearly white residuals while assigning an
incorrect semantic label to stochastic persistence. Conversely, at high SNR,
small residuals can make modest leakage of a deterministic component visible
and move DW outside the reference interval.

DW should therefore be read as a check for unresolved serial dependence after
a process claim, not as the primary measure of classification accuracy.

**Boundary cases.** This study includes two deliberately difficult boundary
cases. The stationary AR(1) is difficult because \(\phi=0.8\) is close enough
to the unit-root value of 1 that, with noise, a finite sample can resemble a
unit-root process. The short terminal regime is difficult because the periodic
behavior begins late: the full series contains too few stable,
regime-consistent repetitions, and the final cycle may be incomplete.
Low detection in these cases is therefore informative about the limits of
the workflow, not evidence that the two generating processes are equivalent.

More generally, low-frequency components are difficult to interpret because
they can arise from smooth noise, stochastic persistence, or a genuine slow
deterministic trend. Distinguishing among these explanations is a fundamental
challenge and a known blind spot of purely spectral or visual SSA inspection.

## Experimental run

### Test the runner

Install the locked environment and run the focused test before starting a
large study:

```bash
uv sync --frozen
PYTHONPATH=src uv run --frozen pytest -q tests/test_simulation_study.py
```

A small smoke run can also be used to verify output writing:

```bash
PYTHONPATH=src uv run --frozen python \
  experiments/run_simulation_study.py \
  --replications 1 \
  --sample-lengths 60 \
  --snr-levels 5 \
  --workers 1 \
  --max-cells 4 \
  --output-dir data/simulation_studies/smoke
```

### Bounded-memory execution

The full study must be run in batches. Each simulation performs SSA
decomposition and process diagnostics, which can retain large temporary arrays
and allocator state. A single long-lived Python process is therefore not a
reliable execution strategy for all 6,000 cells on a typical workstation.
An earlier full run was terminated after 4,611 cells when this constraint was
not enforced.

Use one worker and at most 50 cells per Python process:

```bash
PYTHONPATH=src uv run --frozen python \
  experiments/run_simulation_study.py \
  --replications 200 \
  --sample-lengths 60 150 400 \
  --snr-levels 2 5 10 \
  --workers 1 \
  --max-cells 50 \
  --output-dir data/simulation_studies
```

Rerun the same command until it reports `6000/6000`. The default study settings
make the sample-length and SNR arguments optional, but stating them explicitly
documents the experimental design.

The same bounded procedure can be automated by starting a fresh interpreter for
each batch:

```bash
for batch in $(seq 1 120); do
  PYTHONPATH=src uv run --frozen python \
    experiments/run_simulation_study.py \
    --replications 200 \
    --sample-lengths 60 150 400 \
    --snr-levels 2 5 10 \
    --workers 1 \
    --max-cells 50 \
    --output-dir data/simulation_studies || exit 1
done
```

Important operating details are:

1. Every batch writes completed rows to
   `simulation_study_raw.csv` before processing ends.
2. A subsequent process reloads that checkpoint and skips completed cases.
3. Do **not** pass `--restart` on continuation batches; it deletes the existing
   checkpoint.
4. Use `--restart` only for the first batch of an intentionally clean rerun.
5. Process caches are cleared after each single-worker case, and the process
   itself is replaced at every batch boundary.
6. Multiple workers are supported, but one worker gives the most predictable
   memory use and is the recommended study configuration.

Summary files are written only after all requested cases are present and the
checkpoint passes validation. If a run stops, rerun the same command without
`--restart`. Duplicate rows and an incomplete experimental design are rejected
before summary generation.

## Results

The tables below summarize the checked-in 6,000-cell baseline for signal-bearing
cases. The AR(1) section reports the later corrected implementation, not the
superseded baseline that contained the trend misclassification. RMSE is
reported on the standardized component scale. DW and location-error results are
conditional on the analyses for which those statistics are available.

### Stationary AR(1) persistence

The AR(1) process has no deterministic trend or recurring cycle. Its
\(\phi=0.8\) coefficient creates persistent, low-frequency stochastic structure.
The sufficient-lag persistence check is intended to stop deterministic SSA
decomposition rather than assign that structure a `Trend` group.

| N | Stochastic persistence | Periodic process | Deterministic trend | `Trend` group |
|---:|---:|---:|---:|---:|
| 60 | 85.0% | 8.0% | 1.0% | 2.0% |
| 150 | 91.0% | 7.0% | 2.0% | 2.0% |
| 400 | 96.0% | 4.0% | 0.0% | 0.0% |

The corrected results are based on 100 replications per sample length. The
\(N=60\) probe also classified 6.0% as stationary irregular; the 150- and
400-observation probes had no stationary-irregular results.

**Artifact confirmation.** The high trend rates in the old run came from the
checkpoint produced before sufficient ADF lag selection was implemented. They
are not a result of the current `stochastic_persistence` assessment. The 150-
observation regression that previously crossed the linear-trend fallback now
reports `stochastic_persistence`, with level-ADF \(p=0.456230\) and
trend-R-squared \(R^2=0.367447\).

The exact focused regression is
`test_sufficient_adf_lag_keeps_ar1_from_linear_trend_override`. A full batched
rerun is still required for published population estimates.



### Logistic trend plus stable period-7 seasonality

| N | Suitable | `Trend` group | `Seasonality` group | Verified period |
|---:|---:|---:|---:|---:|
| 60 | 100.0% | 29.5% | 99.8% | 100.0% |
| 150 | 100.0% | 18.8% | 100.0% | 100.0% |
| 400 | 100.0% | 14.0% | 100.0% | 100.0% |

Across all 1,800 replications:

- suitability was 100.0%;
- period verification was 100.0%;
- seasonal grouping was 99.9%;
- trend grouping was 20.8%;
- mean standardized seasonal RMSE was 0.195;
- mean standardized trend RMSE was 0.239.

**What works.** Stable global periodicity is the strongest result in the study.
`tseda` verified the period-7 structure in every replication without receiving
the period as an input.

**Corner case.** The trend and seasonal components are not always separated
semantically. A dominant seasonal pair can absorb or obscure the low-frequency
singleton that represents the logistic trend. Numerical trend recovery can
therefore be better than the frequency of an explicit `Trend` group suggests.

**Effect of SNR.** Period verification remained at 100% at SNR 2, 5, and 10.
DW convergence was approximately 96.0%, 71.3%, and 21.7%, respectively. The
high-SNR decline does not indicate loss of periodic evidence. It indicates that
small amounts of deterministic leakage dominate a very small residual.

### Short terminal period-4 regime

In this design, the final 35% of the series contains a period-4 cycle; the
earlier 65% does not. This is an intentional challenge case for the full-series
workflow. It represents an operational series that has changed recently and
whose collection boundary does not necessarily coincide with the end of a
periodic cycle. The available record may end shortly after the cycle boundary,
with a partial or weakly represented terminal repetition. The analyst therefore
faces two simultaneous questions: whether the process changed and which recent
observations belong to the new regime.

Periodicity verification also requires a minimum amount of recurrence. The
default is five complete cycles, controlled by
`process_periodicity.min_complete_cycles` in
`src/tseda/config/tseda_config.yaml`. For a period-4 candidate, this means that
at least 20 observations in the analyzed segment are required at the default
setting. The value is configurable.

The terminal segments in this design contain approximately 21, 53, and 140
observations for \(N=60,150,400\), respectively. Thus, this study does not
primarily fail because the terminal segment has fewer than five nominal
period-4 cycles. Instead, the full-series analysis mixes that evidence with
earlier non-periodic data, and the collection endpoint can leave the final
repetition incomplete. The cycle requirement remains relevant when an analyst
trims a shorter terminal window: if the retained segment falls below the
configured minimum, the tool cannot support a periodic claim.

| N | Suitable | `Trend` group | `Seasonality` group | Verified period |
|---:|---:|---:|---:|---:|
| 60 | 20.7% | 20.7% | 2.3% | 20.2% |
| 150 | 13.3% | 13.3% | 11.5% | 12.3% |
| 400 | 0.3% | 0.3% | 0.0% | 0.3% |

Only 11.4% of the 1,800 replications passed full-series suitability, 10.9%
verified any period, and 4.6% received a seasonal group.

**What works.** The tool usually avoids treating the short terminal cycle as a
global pattern. Rejecting the full series is often preferable to applying the
recent cycle to older observations.

**Corner case.** Rejection alone does not identify the local regime. The tool
cannot reliably tell whether the recent data contain a new periodic process or
only irregular behavior. Too few complete cycles, especially with a partial
final cycle, prevent a confident conclusion.

**Effect of sample length.** Absolute evidence in the terminal regime grows with
\(N\), but it remains only 35% of the full series. The increasing amount of
pre-regime history dilutes the local signal in global diagnostics. Detection
therefore fell as total length increased.

**Effect of noise.** SNR had little ability to overcome the structural
identifiability problem. Across SNR 2, 5, and 10, period verification remained
near 10–12%. This indicates that segmentation, rather than signal amplitude
alone, is the principal limiting factor.

**Likely cause.** The evaluated evidence is global, whereas the periodic
behavior is local and the observation endpoint is not aligned with the cycle.
Full-series spectral and SSA tests therefore mix pre-regime observations with a
truncated terminal regime.

**Role of analyst judgment.** A skilled analyst can often resolve this case by
using domain evidence to identify the approximate regime boundary, trimming
the older non-periodic history, and rerunning the analysis on the recent
segment. Trimming should be motivated by a process change, sampling policy, or
operational break—not by repeatedly removing observations until a desired
period appears. The study includes this difficult case to expose the tool's
boundary and to show when analyst-guided segmentation is necessary; it does not
assume that automatic full-series decomposition should infer the regime
boundary without additional evidence.

### Stable signal with a residual-variance shift

The DGP retains the same trend and period-7 seasonality throughout. At the
midpoint, only the scale of the residual changes.

| N | Period verified | `Trend` group | `Seasonality` group | CP hit | Mean CP error | Mean markers reported |
|---:|---:|---:|---:|---:|---:|---:|
| 60 | 99.8% | 28.0% | 95.5% | 94.2% | 1.99 | 1.77 |
| 150 | 100.0% | 15.7% | 91.2% | 99.7% | 1.68 | 2.70 |
| 400 | 100.0% | 13.8% | 88.2% | 100.0% | 1.32 | 3.67 |

Across the complete 1,800-cell design, period verification was 99.9%,
change-point hit rate was 97.9%, and mean location error among detected
midpoints was 1.66 observations.

**What works.** Periodic structure remains identifiable when the residual
variance changes. The primary change point is localized with high accuracy.

**Corner case.** Specificity is lower than sensitivity. The detector reported
2.71 markers on average for a DGP with one true variance shift. The number of
extra markers increased with sample length and SNR.

**Likely cause.** PELT is sensitive to local residual dispersion and to the
remaining deterministic leakage. Longer records provide more opportunities
for a statistically meaningful residual fluctuation to be segmented. The
principal marker should therefore be distinguished from the full marker set.

## Consolidated findings

| Ground truth | Suitability | Period verified | `Trend` group | `Seasonality` group | Main interpretation |
|---|---:|---:|---:|---:|---|
| Stationary AR(1) | 4.0--15.0% in the 300-cell corrected probe | 4.0--8.0% in the 300-cell corrected probe | 0.0--2.0% in the 300-cell corrected probe | Not identified as a recurring seasonal process in the corrected probe | The corrected run classifies persistent low-frequency structure as stochastic persistence and does not assign a trend group. |
| Stable trend + period 7 | 100.0% | 100.0% | 20.8% | 99.9% | Periodicity is clear. Separating the trend from the seasonal pair is less reliable. |
| Terminal period 4 | 11.4% | 10.9% | 11.4% | 4.6% | This is an expected corner case: the full series lacks enough consistent evidence for a global seasonal claim. |
| Trend + seasonality with variance shift | 99.9% | 99.9% | 19.2% | 91.6% | Periodicity and the main change point are detected well. Extra change points are common. |

Across the study:

1. **Stable periodicity is detected reliably.**
2. **Low-frequency structure is difficult to interpret.** It may be trend,
   persistence, or smooth noise.
3. **Local regimes are difficult to detect from the full series.** They require
   enough consistent cycles or an analyst-defined segment.
4. **Persistence, when present, requires dedicated analysis.** It should not
   be interpreted as deterministic trend from SSA alone.
5. **High-SNR residuals need careful interpretation.** Smaller residual noise
   makes minor reconstruction leakage easier to detect with DW.

## Status of the baseline and subsequent changes

The 6,000-cell percentages above are the checked-in full-study baseline for the
signal-bearing cases. The old AR(1) trend and seasonality percentages came from
a pre-correction checkpoint and are not included here. They motivated stronger
stochastic-persistence classification, AR(1)-null periodicity checks,
final-window pair remapping, and trend/seasonality separation.

These implementation changes require a new immutable 6,000-cell batched rerun
before the corrected rates can be reported as the final performance of the
current release. Focused regressions verify the corrected control cases, but
they do not replace the full study. For publication, the baseline and the
post-change rerun should be retained as separate artifacts with source,
configuration, package-lock, and environment information.
