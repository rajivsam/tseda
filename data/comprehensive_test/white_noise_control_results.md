# White-noise negative control

Single-shot synthetic package guardrail; not an observational dataset and not part of the 6,000-cell replicated simulation baseline.

| Field | Result |
|---|---|
| Artifact SHA-256 | `4a37f8baff61b44fac3b03722b89fbe9c23007d5fb1a3b6bd43e59165e8e90b6` |
| Samples | 720 |
| Sampling | 2026-01-25 06:15:37.909964 to 2026-02-24 05:15:37.909964 |
| Process classification | `diffuse_noise` |
| Suitability | `unsuitable` |
| Retained deterministic components | none |
| Verified periods | none |
| Recommendation | Stop deterministic SSA reconstruction; consider a noise-oriented, stochastic, count, anomaly, or domain-specific model as appropriate. |

Producing test: `PYTHONPATH=src pytest tests/test_comprehensive_dataset.py::test_white_noise_negative_control -q`.
