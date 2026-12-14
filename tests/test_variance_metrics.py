import numpy as np
import pytest

from tseda.decomposition.variance_metrics import compute_reconstruction_variance


def test_compute_reconstruction_variance_preserves_reconstruction_r_squared() -> None:
    observed = np.array([1.0, 2.0, 4.0, 8.0])

    explained, unexplained = compute_reconstruction_variance(observed, observed)

    assert explained == pytest.approx(100.0)
    assert unexplained == pytest.approx(0.0)


def test_compute_reconstruction_variance_preserves_negative_explained_values() -> None:
    observed = np.array([0.0, 1.0, 2.0])
    worse_than_mean = np.zeros(3)

    explained, unexplained = compute_reconstruction_variance(observed, worse_than_mean)

    assert explained == pytest.approx(-150.0)
    assert unexplained == pytest.approx(250.0)
    assert explained + unexplained == pytest.approx(100.0)


@pytest.mark.parametrize(
    ("observed", "reconstructed"),
    [
        ([], []),
        ([1.0, 2.0], [1.0]),
        ([1.0, 1.0], [1.0, 1.0]),
        ([1.0, np.nan], [1.0, 2.0]),
        ([[1.0, 2.0]], [[1.0, 2.0]]),
    ],
)
def test_compute_reconstruction_variance_rejects_invalid_inputs(
    observed: object,
    reconstructed: object,
) -> None:
    with pytest.raises(ValueError):
        compute_reconstruction_variance(observed, reconstructed)
