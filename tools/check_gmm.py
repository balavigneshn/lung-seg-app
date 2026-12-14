"""Check that the JSON GMM gives exactly the same labels as the original joblib model.

Needs scikit-learn and joblib (not needed by the app itself):

    uv run --with scikit-learn --with joblib python tools/check_gmm.py path\\to\\GMM_parameters_COVID-19.joblib
"""

import sys
from pathlib import Path

import joblib
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from segapp.engine.gmm import DensityGMM  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    old = joblib.load(sys.argv[1])
    new = DensityGMM.load(ROOT / "models" / "gmm_covid19.json")

    # Every integer HU, plus a fine float grid, plus random values, in float32 like the pipeline.
    grids = {
        "integer HU -1024..3071": np.arange(-1024, 3072),
        "0.01 HU steps -1000..500": np.arange(-1000, 500, 0.01),
        "random floats": np.random.default_rng(0).uniform(-1100, 4000, 2_000_000),
    }
    ok = True
    for name, grid in grids.items():
        x = grid.astype(np.float32)
        expected = old.predict(x.reshape(-1, 1))
        got = new.predict(x)
        mismatches = int(np.count_nonzero(expected != got))
        ok &= mismatches == 0
        print(f"{name:28s} {x.size:>9,d} values  mismatches: {mismatches}")

    sorted_old = np.argsort([float(c[0]) for c in old.means_])
    same_order = np.array_equal(sorted_old, new.components_by_mean())
    ok &= same_order
    print(f"class order by mean HU identical: {same_order}")
    print("RESULT:", "IDENTICAL" if ok else "DIFFERENT")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
