"""Density classification with the fitted Gaussian mixture.

The model was fitted with scikit-learn and saved as a joblib pickle. Pickles
break across library versions, so its numbers are stored in a plain JSON file
and the prediction is done here with NumPy. The formula is the one
scikit-learn's GaussianMixture.predict uses for 'full' covariances, so the
labels are identical (checked by tools/check_gmm.py).
"""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Voxels are classified in chunks to keep memory use flat on large scans.
_CHUNK = 2_000_000


@dataclass(frozen=True)
class DensityGMM:
    weights: np.ndarray              # (k,)
    means: np.ndarray                # (k,) HU
    precisions_cholesky: np.ndarray  # (k,) 1 / standard deviation

    @classmethod
    def load(cls, path: Path) -> "DensityGMM":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("covariance_type") != "full":
            raise ValueError(f"Unsupported covariance type in {path}")
        return cls(
            weights=np.asarray(data["weights"], dtype=np.float64),
            means=np.asarray(data["means"], dtype=np.float64),
            precisions_cholesky=np.asarray(data["precisions_cholesky"], dtype=np.float64),
        )

    @property
    def n_components(self) -> int:
        return len(self.weights)

    def predict(self, values: np.ndarray) -> np.ndarray:
        """Most likely component index for each value (same as sklearn's predict)."""
        values = np.asarray(values).reshape(-1)
        out = np.empty(values.shape, dtype=np.int64)
        for start in range(0, values.size, _CHUNK):
            out[start:start + _CHUNK] = self._weighted_log_prob(values[start:start + _CHUNK]).argmax(axis=1)
        return out

    def _weighted_log_prob(self, x: np.ndarray) -> np.ndarray:
        # sklearn: log N(x | mu, sigma) + log(weight), written with the precision Cholesky factor.
        prec = self.precisions_cholesky
        x = x.reshape(-1, 1)
        y = x * prec[None, :] - (self.means * prec)[None, :]
        log_prob = -0.5 * (np.log(2 * np.pi) + y ** 2) + np.log(prec)[None, :]
        return log_prob + np.log(self.weights)[None, :]

    def components_by_mean(self) -> np.ndarray:
        """Component indices sorted from lowest to highest mean HU."""
        return np.argsort(self.means)

    def classify(self, values: np.ndarray) -> np.ndarray:
        """Class label 1..k for each value, where class 1 has the lowest mean HU."""
        component = self.predict(values)
        to_class = np.empty(self.n_components, dtype=np.uint8)
        to_class[self.components_by_mean()] = np.arange(1, self.n_components + 1, dtype=np.uint8)
        return to_class[component]
