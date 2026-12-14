"""Observation-scale reconstruction variance metrics."""

from __future__ import annotations

from typing import Any

import numpy as np


def compute_reconstruction_variance(
    observed: Any,
    reconstructed: Any,
) -> tuple[float, float]:
    """Return explained and unexplained variance percentages.

    The calculation uses residual sum of squares relative to the centered
    total sum of squares. Negative explained values are retained when the
    reconstruction is worse than predicting the observed mean.
    """
    observed_values = np.asarray(observed, dtype=float)
    reconstructed_values = np.asarray(reconstructed, dtype=float)
    if observed_values.ndim != 1 or reconstructed_values.ndim != 1:
        raise ValueError("observed and reconstructed must be one-dimensional.")
    if observed_values.size == 0 or reconstructed_values.size != observed_values.size:
        raise ValueError("observed and reconstructed must have the same non-zero length.")
    if not np.isfinite(observed_values).all() or not np.isfinite(
        reconstructed_values
    ).all():
        raise ValueError("observed and reconstructed must contain only finite values.")

    total_sum_of_squares = float(
        np.sum((observed_values - np.mean(observed_values)) ** 2)
    )
    if total_sum_of_squares <= np.finfo(float).eps:
        raise ValueError("observed must have non-zero variance.")

    residual_sum_of_squares = float(
        np.sum((observed_values - reconstructed_values) ** 2)
    )
    explained = 100.0 * (
        1.0 - residual_sum_of_squares / total_sum_of_squares
    )
    return explained, 100.0 - explained
