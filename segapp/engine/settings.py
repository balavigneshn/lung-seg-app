"""Fixed analysis settings, class names, and where the bundled model files live.

The values are the validated ones from the original Automated.py. Every
processed series saves a copy of them (settings.json) next to its results.
"""

import sys
from dataclasses import asdict, dataclass
from pathlib import Path

# Density classes in the averaged segmentation (label value -> name).
# Class 1 has the lowest mean HU in the GMM, class 5 the highest.
SEGMENT_NAMES = {
    1: "Air",
    2: "Healthy lungs",
    3: "Ground glass opacity",
    4: "Consolidation",
    5: "Other dense tissue",
}

# Short names for logs and narrow table columns.
SHORT_NAMES = {1: "Air", 2: "Healthy lung", 3: "GGO", 4: "Consolidation", 5: "Other dense tissue"}


def app_data_dir() -> Path:
    """Per-user folder for the app's own logs (%LOCALAPPDATA%\\LungDensitySeg on Windows)."""
    import os

    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    folder = Path(base) / "LungDensitySeg"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def resource_dir() -> Path:
    """Folder holding the bundled `models` folder, in development and in the built app."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class PipelineSettings:
    # Radiomics (validated settings from the original script).
    bin_width: int = 25
    resampled_spacing: tuple[float, float, float] = (5, 5, 5)
    symmetrical_glcm: bool = True
    interpolator: str = "sitkBSpline"
    original_feature_classes: tuple[str, ...] = ("glcm", "gldm", "glrlm", "glszm", "ngtdm")
    wavelet_feature_classes: tuple[str, ...] = ("firstorder", "glcm", "gldm", "glrlm", "glszm", "ngtdm")

    # Segmentation.
    hu_floor: float = -1000.0       # CT values below this are set to it before the GMM
    median_filter_size: int = 4     # the "averaged" segmentation

    # Series selection: excludes dose reports and most scouts.
    min_slices: int = 10
    min_matrix: int = 64

    # Bundled model files, relative to resource_dir().
    lungmask_weights: str = "models/unet_r231-d5d2fc3d.pth"
    gmm_parameters: str = "models/gmm_covid19.json"
    lungmask_batch_size: int = 20

    def path(self, relative: str) -> Path:
        return resource_dir() / relative

    def to_dict(self) -> dict:
        return asdict(self)
