"""The processing steps for one CT series.

Ported from Automated.py. Changes from the original:
- only the averaged (median-filtered) segmentation is saved and analysed;
- the GMM is the JSON copy of the original model (identical labels);
- the lungmask weights are loaded from the bundled file, so no download;
- the lung-mask QC (assess_lung_mask) is now run and saved;
- a small summary.csv with the volume of each class is added;
- the five classes' radiomics can run in parallel (same numbers, less time).

Files written into `out_dir` (the series' results folder):
    CT.nii.gz              the CT from DICOM
    lung_mask.nii.gz       binary lung mask (lungmask R231)
    segmentation.nii.gz    averaged density classes, labels 1-5 (see SEGMENT_NAMES)
    summary.csv            voxels, mL and % of lung per class
    radiomics.csv          one row per class
    details/               series_metadata.json, settings.json, qc.json,
                           timings.json, processing.log
"""

import csv
import json
import logging
import platform
import time
from concurrent.futures import Executor
from pathlib import Path
from typing import Callable

import numpy as np
import SimpleITK as sitk
from scipy.ndimage import median_filter

from .. import __version__
from .discovery import SeriesRecord, ordered_series_files
from .gmm import DensityGMM
from .settings import SEGMENT_NAMES, SHORT_NAMES, PipelineSettings

log = logging.getLogger("segapp.pipeline")

ProgressFn = Callable[[int, str], None]

CT_FILE = "CT.nii.gz"
LUNG_MASK_FILE = "lung_mask.nii.gz"
SEGMENTATION_FILE = "segmentation.nii.gz"
SUMMARY_FILE = "summary.csv"
RADIOMICS_FILE = "radiomics.csv"
DETAILS_DIR = "details"
METADATA_FILE = f"{DETAILS_DIR}/series_metadata.json"
SETTINGS_FILE = f"{DETAILS_DIR}/settings.json"
QC_FILE = f"{DETAILS_DIR}/qc.json"
TIMINGS_FILE = f"{DETAILS_DIR}/timings.json"
LOG_FILE = f"{DETAILS_DIR}/processing.log"
REQUIRED_FILES = (CT_FILE, LUNG_MASK_FILE, SEGMENTATION_FILE, RADIOMICS_FILE, SUMMARY_FILE, METADATA_FILE)


class StepTimer:
    """Seconds spent in each step, written to details/timings.json."""

    def __init__(self):
        self.times: dict[str, float] = {}
        self._name, self._start = None, 0.0

    def start(self, name: str):
        self.stop()
        self._name, self._start = name, time.perf_counter()

    def stop(self):
        if self._name:
            self.times[self._name] = round(time.perf_counter() - self._start, 1)
            self._name = None


def process_series(record: SeriesRecord, out_dir: Path, settings: PipelineSettings, progress: ProgressFn,
                   executor: Executor | None = None) -> dict:
    """Process one series. `executor` (optional) runs the radiomics classes in parallel."""
    out_dir = Path(out_dir)
    (out_dir / DETAILS_DIR).mkdir(parents=True, exist_ok=True)
    metadata = record.metadata()
    _write_json(out_dir / METADATA_FILE, metadata)
    _write_json(out_dir / SETTINGS_FILE, {"settings": settings.to_dict(), "software": software_versions()})
    timer = StepTimer()
    total_start = time.perf_counter()

    progress(2, "Reading DICOM")
    timer.start("read_dicom")
    ct_img = convert_series_to_nifti(record, out_dir / CT_FILE, settings)

    progress(8, "Loading the lung model")
    timer.start("load_lung_model")
    get_inferer(settings)

    progress(12, "Finding the lungs (lungmask)")
    timer.start("lungmask")
    predicted_mask = run_lungmask(ct_img, settings)
    qc = assess_lung_mask(predicted_mask, ct_img)
    _write_json(out_dir / QC_FILE, qc)

    progress(60, "Classifying lung density")
    timer.start("density_classes")
    lung_mask, averaged = segment_density(ct_img, predicted_mask, settings)
    del predicted_mask
    _write_like(lung_mask, ct_img, out_dir / LUNG_MASK_FILE)
    _write_like(averaged, ct_img, out_dir / SEGMENTATION_FILE)
    write_summary(averaged, lung_mask, ct_img, out_dir / SUMMARY_FILE)
    del lung_mask, averaged, ct_img

    progress(68, "Computing radiomics")
    timer.start("radiomics")
    extract_radiomics(
        out_dir / CT_FILE, out_dir / SEGMENTATION_FILE, metadata, out_dir / RADIOMICS_FILE, settings,
        lambda done, total, name: progress(68 + int(31 * done / total), f"Computing radiomics ({done}/{total} classes)"),
        executor,
    )
    timer.stop()
    timer.times["total"] = round(time.perf_counter() - total_start, 1)
    _write_json(out_dir / TIMINGS_FILE, timer.times)
    log.info("Step times (s): %s", timer.times)
    progress(100, "Finished")
    return timer.times


# ------------------------------------------------------------------
# DICOM -> CT_volume.nii.gz
# ------------------------------------------------------------------

def convert_series_to_nifti(record: SeriesRecord, output_path: Path, settings: PipelineSettings) -> sitk.Image:
    files = ordered_series_files(record)
    if len(files) < settings.min_slices:
        raise RuntimeError(f"Insufficient image files: {len(files)}")

    reader = sitk.ImageSeriesReader()
    reader.SetFileNames(files)
    image = reader.Execute()
    if image.GetDimension() != 3:
        raise RuntimeError(f"Expected a 3D CT; got {image.GetDimension()}D")

    sitk.WriteImage(image, str(output_path), True)

    # Reload and validate. The reloaded image is used from here on, as in the original.
    check = sitk.ReadImage(str(output_path))
    if check.GetSize() != image.GetSize():
        raise RuntimeError("CT NIfTI size verification failed.")
    if not np.allclose(check.GetSpacing(), image.GetSpacing(), rtol=1e-5, atol=1e-5):
        raise RuntimeError(
            f"CT NIfTI spacing verification failed. Before saving: {image.GetSpacing()}, "
            f"after reloading: {check.GetSpacing()}"
        )
    array = sitk.GetArrayViewFromImage(check)
    log.info("CT converted: %s | size=%s | spacing=%s", output_path, check.GetSize(), check.GetSpacing())
    log.info("CT intensity range: %.2f to %.2f", float(np.min(array)), float(np.max(array)))
    return check


# ------------------------------------------------------------------
# Lung mask + GMM density segmentation
# ------------------------------------------------------------------

_inferer = None


def get_inferer(settings: PipelineSettings):
    """The lungmask R231 model, loaded once per worker process and then reused."""
    global _inferer
    if _inferer is None:
        from lungmask.mask import LMInferer  # imports torch; only the worker process needs it

        weights = settings.path(settings.lungmask_weights)
        if not weights.exists():
            raise FileNotFoundError(f"lungmask weights not found: {weights}")
        _inferer = LMInferer(
            modelpath=str(weights),
            batch_size=settings.lungmask_batch_size,
            volume_postprocessing=True,
            tqdm_disable=True,
        )
    return _inferer


def run_lungmask(ct_img: sitk.Image, settings: PipelineSettings) -> np.ndarray:
    """lungmask R231 with its default settings, as `mask.apply(ct_img)` in the original."""
    log.info("Generating lung mask using lungmask model.")
    predicted = np.asarray(get_inferer(settings).apply(ct_img), dtype=np.uint8)
    expected = sitk.GetArrayViewFromImage(ct_img).shape
    if predicted.shape != expected:
        raise RuntimeError(f"Lung mask shape {predicted.shape} does not match CT shape {expected}.")
    return predicted


def segment_density(ct_img: sitk.Image, predicted_mask: np.ndarray, settings: PipelineSettings):
    """Binary lung mask and the averaged density segmentation (labels 1-5)."""
    ct = sitk.GetArrayFromImage(ct_img).astype(np.float32)
    ct[ct < settings.hu_floor] = settings.hu_floor

    # lungmask labels 1 and 2 are the two lungs; combine them.
    lung_mask = (predicted_mask > 0).astype(np.uint8)
    lung_voxels = int(np.count_nonzero(lung_mask))
    log.info("Lung mask generated: %d lung voxels.", lung_voxels)
    if lung_voxels == 0:
        raise RuntimeError("The model generated an empty lung mask.")

    model = DensityGMM.load(settings.path(settings.gmm_parameters))
    lung_values = ct[lung_mask == 1]
    labels = np.zeros(ct.shape, dtype=np.uint8)
    labels[lung_mask == 1] = model.classify(lung_values)
    for class_id, component in enumerate(model.components_by_mean(), start=1):
        log.info("GMM component %d, mean %.2f HU -> label %d (%s)",
                 component, float(model.means[component]), class_id, SHORT_NAMES[class_id])
    log.info("Original segmentation label counts: %s", _counts(labels))

    # The averaged segmentation: 4x4x4 voxel median filter on the labels.
    averaged = np.rint(median_filter(labels, size=settings.median_filter_size)).astype(np.uint8)
    log.info("Averaged segmentation label counts: %s", _counts(averaged))
    return lung_mask, averaged


def assess_lung_mask(predicted_mask: np.ndarray, ct_img: sitk.Image) -> dict:
    """Screening checks on the lungmask result (from the original script). Not a guarantee."""
    labels, counts = np.unique(predicted_mask, return_counts=True)
    label_counts = {int(label): int(count) for label, count in zip(labels, counts)}
    warnings = []

    lung_voxels = int(np.count_nonzero(predicted_mask > 0))
    if lung_voxels == 0:
        warnings.append("EMPTY_MASK")
    unexpected = [label for label in label_counts if label not in (0, 1, 2)]
    if unexpected:
        warnings.append(f"UNEXPECTED_LABELS:{unexpected}")
    right, left = label_counts.get(1, 0), label_counts.get(2, 0)
    if right == 0 or left == 0:
        warnings.append("MISSING_LUNG_LABEL")
    if right > 0 and left > 0 and min(right, left) / max(right, left) < 0.10:
        warnings.append("HIGHLY_UNBALANCED_LUNG_LABEL_VOLUMES")

    voxel_ml = float(np.prod(ct_img.GetSpacing())) / 1000.0
    coords = np.nonzero(predicted_mask > 0)
    extent = None
    if len(coords[0]):
        extent = {name: [int(c.min()), int(c.max())] for name, c in zip(("z_slices", "y_pixels", "x_pixels"), coords)}

    result = {
        "label_counts": label_counts,
        "lung_voxels": lung_voxels,
        "physical_volumes_ml": {label: round(count * voxel_ml, 2) for label, count in label_counts.items() if label},
        "extent": extent,
        "warnings": warnings,
    }
    log.info("Lung mask QC: %s", result)
    return result


def write_summary(averaged: np.ndarray, lung_mask: np.ndarray, ct_img: sitk.Image, path: Path) -> None:
    voxel_ml = float(np.prod(ct_img.GetSpacing())) / 1000.0
    lung_voxels = int(np.count_nonzero(lung_mask))
    counts = np.bincount(averaged.ravel(), minlength=len(SEGMENT_NAMES) + 1)
    rows = []
    for label, name in SEGMENT_NAMES.items():
        n = int(counts[label])
        rows.append({
            "Segment Label": label,
            "Segment Name": name,
            "Voxels": n,
            "Volume_mL": round(n * voxel_ml, 1),
            "Percent_of_lung": round(100.0 * n / lung_voxels, 2) if lung_voxels else "",
        })
    rows.append({
        "Segment Label": "", "Segment Name": "Lung (lungmask)", "Voxels": lung_voxels,
        "Volume_mL": round(lung_voxels * voxel_ml, 1), "Percent_of_lung": 100.0,
    })
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


# ------------------------------------------------------------------
# Radiomics (averaged segmentation only)
# ------------------------------------------------------------------

def create_extractors(settings: PipelineSettings):
    from radiomics import featureextractor, setVerbosity

    setVerbosity(logging.WARNING)
    # PyRadiomics logs every step at INFO level; keep only warnings and errors.
    logging.getLogger("radiomics").setLevel(logging.WARNING)
    # This GLCM note repeats for every image type and carries no information.
    logging.getLogger("radiomics.glcm").setLevel(logging.ERROR)
    params = {
        "binWidth": settings.bin_width,
        "resampledPixelSpacing": list(settings.resampled_spacing),
        "symmetricalGLCM": settings.symmetrical_glcm,
        "interpolator": settings.interpolator,
    }
    original = featureextractor.RadiomicsFeatureExtractor(**params)
    original.disableAllFeatures()
    for feature_class in settings.original_feature_classes:
        original.enableFeatureClassByName(feature_class)
    original.disableAllImageTypes()
    original.enableImageTypeByName("Original")

    wavelet = featureextractor.RadiomicsFeatureExtractor(**params)
    wavelet.disableAllFeatures()
    for feature_class in settings.wavelet_feature_classes:
        wavelet.enableFeatureClassByName(feature_class)
    wavelet.disableAllImageTypes()
    wavelet.enableImageTypeByName("Wavelet")
    return original, wavelet


def check_geometry(image: sitk.Image, segmentation: sitk.Image) -> None:
    if image.GetSize() != segmentation.GetSize():
        raise RuntimeError("CT and segmentation sizes do not match.")
    if not np.allclose(image.GetSpacing(), segmentation.GetSpacing(), rtol=1e-5, atol=1e-5):
        raise RuntimeError("CT and segmentation spacing do not match.")
    if not np.allclose(image.GetOrigin(), segmentation.GetOrigin(), rtol=0, atol=1e-4):
        raise RuntimeError("CT and segmentation origins do not match.")
    if not np.allclose(image.GetDirection(), segmentation.GetDirection(), rtol=0, atol=1e-5):
        raise RuntimeError("CT and segmentation directions do not match.")


def radiomics_for_class(ct_path: str, segmentation_path: str, label_value: int, segment_name: str,
                        metadata: dict, settings: PipelineSettings) -> tuple[dict, str]:
    """One row of radiomics.csv. Runs in the worker or in a helper process.

    Returns the row and an error text ("" when it worked). The computation is the
    original script's, one class at a time, so running classes in parallel gives
    the same numbers as running them one after another.
    """
    image = sitk.ReadImage(str(ct_path))
    segmentation = sitk.ReadImage(str(segmentation_path))
    check_geometry(image, segmentation)
    original_extractor, wavelet_extractor = create_extractors(settings)
    seg_array = sitk.GetArrayFromImage(segmentation)

    binary_array = (seg_array == label_value).astype(np.uint8)
    del seg_array
    voxel_count = int(binary_array.sum())
    row = {
        "Patient ID": metadata["patient_id"],
        "Series UID": metadata["series_uid"],
        "Acquisition Date": metadata["acquisition_date"],
        "Series Description": metadata["series_description"],
        "Series Number": metadata["series_number"],
        "Convolution Kernel": metadata["kernel"],
        "Segmentation Type": "Averaged",
        "Image type": f"Averaged lung density segmentation_segment_{segment_name}",
        "Segment Label": label_value,
        "Segment Name": segment_name,
        "Mask Voxels": voxel_count,
    }
    # Keep the expected row even if this class is empty.
    if voxel_count == 0:
        row["Extraction Error"] = "Empty segmentation class"
        return row, ""

    binary_mask = sitk.GetImageFromArray(binary_array)
    binary_mask.CopyInformation(segmentation)
    try:
        features = [
            {k: v for k, v in extractor.execute(image, binary_mask, label=1).items()
             if not k.startswith("diagnostics_")}
            for extractor in (original_extractor, wavelet_extractor)
        ]
        for group in features:
            row.update(group)
        return row, ""
    except Exception as exc:
        import traceback

        row["Extraction Error"] = f"{type(exc).__name__}: {exc}"
        return row, traceback.format_exc()


def extract_radiomics(ct_path: Path, segmentation_path: Path, metadata: dict, output_csv: Path,
                      settings: PipelineSettings, progress: Callable[[int, int, str], None],
                      executor: Executor | None = None) -> None:
    import pandas as pd

    check_geometry(sitk.ReadImage(str(ct_path)), sitk.ReadImage(str(segmentation_path)))
    items = list(SEGMENT_NAMES.items())
    total = len(items)
    progress(0, total, "")
    args = [(str(ct_path), str(segmentation_path), label, name, metadata, settings) for label, name in items]

    if executor is None:
        results = []
        for done, a in enumerate(args, start=1):
            log.info("Averaged | label %d | %s", a[2], a[3])
            results.append(radiomics_for_class(*a))
            progress(done, total, a[3])
    else:
        log.info("Radiomics: %d classes in parallel", total)
        futures = [executor.submit(radiomics_for_class, *a) for a in args]
        done = 0
        from concurrent.futures import as_completed

        for _ in as_completed(futures):
            done += 1
            progress(done, total, "")
        results = [f.result() for f in futures]  # in label order, whatever finished first

    rows = []
    for (label, name), (row, error) in zip(items, results):
        if row.get("Extraction Error") == "Empty segmentation class":
            log.warning("Empty class: Averaged | label %d", label)
        elif error:
            log.error("Radiomics failed for Averaged label %d\n%s", label, error)
        rows.append(row)

    df = pd.DataFrame(rows)
    df.to_csv(output_csv, index=False)
    log.info("Radiomics saved: %s | shape %s", output_csv, df.shape)


# ------------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------------

def software_versions() -> dict:
    from importlib.metadata import version

    versions = {"segapp": __version__, "python": platform.python_version()}
    for package in ("numpy", "SimpleITK", "scipy", "pydicom", "pyradiomics", "lungmask", "torch", "pandas"):
        try:
            versions[package] = version(package)
        except Exception:
            versions[package] = "unknown"
    return versions


def _counts(array: np.ndarray) -> dict:
    values, counts = np.unique(array, return_counts=True)
    return {int(v): int(c) for v, c in zip(values, counts)}


def _write_like(array: np.ndarray, reference: sitk.Image, path: Path) -> None:
    image = sitk.GetImageFromArray(array.astype(np.uint8))
    image.CopyInformation(reference)
    sitk.WriteImage(sitk.Cast(image, sitk.sitkUInt8), str(path), True)


def _write_json(path: Path, data: dict) -> None:
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
