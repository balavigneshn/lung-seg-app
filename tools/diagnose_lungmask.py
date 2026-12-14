"""Run lungmask exactly as Automated.py does, and print the versions used.

Run it with the SAME Python you use for Automated.py:

    python tools/diagnose_lungmask.py "<a CT_volume.nii.gz>"

Then run it with the app's Python and compare the two outputs:

    uv run python tools/diagnose_lungmask.py "<the same CT_volume.nii.gz>"
"""

import sys
import warnings

warnings.filterwarnings("ignore")


def version_of(package):
    try:
        from importlib.metadata import version
        return version(package)
    except Exception:
        return "not installed"


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print("Python:", sys.version.split()[0], "|", sys.executable)
    for package in ("lungmask", "torch", "numpy", "SimpleITK", "scikit-image", "fill-voids", "scipy",
                    "pyradiomics", "scikit-learn"):
        print(f"  {package:13s} {version_of(package)}")

    import numpy as np
    import SimpleITK as sitk
    import lungmask
    from lungmask import mask

    print("lungmask file:", lungmask.__file__)
    ct_img = sitk.ReadImage(sys.argv[1])
    print("CT size:", ct_img.GetSize(), "spacing:", ct_img.GetSpacing())
    predicted = np.asarray(mask.apply(ct_img), dtype=np.uint8)  # same call as Automated.py
    labels, counts = np.unique(predicted, return_counts=True)
    print("Label counts:", {int(k): int(v) for k, v in zip(labels, counts)})
    print("LUNG VOXELS:", int(np.count_nonzero(predicted)))


if __name__ == "__main__":
    main()
