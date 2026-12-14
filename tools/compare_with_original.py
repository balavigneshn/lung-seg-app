"""Compare the app's results with the original Automated.py output.

    uv run python tools/compare_with_original.py "<app results folder>" "<original results folder>"

Each folder can be a whole results folder or a single series folder. Series are
matched by their DICOM series UID, so the two folder layouts may differ.

It checks two things:
1. the averaged segmentation: the number of voxels whose label differs.
2. radiomics: the app's radiomics.csv against the "Averaged" rows of the
   original radiomics_combined.csv. Numeric columns must match to 1e-6 (relative).
"""

import sys
from pathlib import Path

import json

import numpy as np
import pandas as pd
import SimpleITK as sitk

APP_MASK, APP_RADIOMICS, APP_META = "segmentation.nii.gz", "radiomics.csv", "details/series_metadata.json"
ORIGINAL_MASK, ORIGINAL_RADIOMICS, ORIGINAL_META = (
    "density_segmentation_averaged.nii.gz", "radiomics_combined.csv", "series_metadata.json")


def compare_masks(app_dir: Path, original_dir: Path) -> bool:
    a = sitk.GetArrayFromImage(sitk.ReadImage(str(app_dir / APP_MASK)))
    b = sitk.GetArrayFromImage(sitk.ReadImage(str(original_dir / ORIGINAL_MASK)))
    if a.shape != b.shape:
        print(f"Mask shapes differ: app {a.shape}, original {b.shape}")
        return False
    differ = int(np.count_nonzero(a != b))
    print(f"Averaged mask: {differ:,} of {a.size:,} voxels differ")
    return differ == 0


def series_uids(root: Path, meta_name: str, required: str) -> dict[str, Path]:
    found = {}
    for meta in root.rglob(Path(meta_name).name):
        folder = meta.parent.parent if meta_name.startswith("details/") else meta.parent
        if (folder / required).exists() and not any(p.endswith(".partial") for p in folder.parts):
            found[json.loads(meta.read_text(encoding="utf-8"))["series_uid"]] = folder
    return found


def find_pairs(app_root: Path, original_root: Path) -> list[tuple[Path, Path]]:
    app = series_uids(app_root, APP_META, APP_RADIOMICS)
    original = series_uids(original_root, ORIGINAL_META, ORIGINAL_RADIOMICS)
    pairs = []
    for uid, folder in sorted(app.items(), key=lambda item: str(item[1])):
        if uid in original:
            pairs.append((folder, original[uid]))
        else:
            print(f"No original result for {folder}; skipped.")
    return pairs


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    app_root, original_root = Path(sys.argv[1]), Path(sys.argv[2])
    for folder in (app_root, original_root):
        if not folder.is_dir():
            sys.exit(f"Folder not found: {folder}")
    pairs = find_pairs(app_root, original_root)
    if not pairs:
        sys.exit("No matching series found. Check that both folders hold Patient_.../Series_... folders.")
    results = []
    for app_dir, original_dir in pairs:
        print(f"\n=== {app_dir}")
        results.append(compare_series(app_dir, original_dir))
    print(f"\nOVERALL: {sum(results)} of {len(results)} series SAME")


def compare_series(app_dir: Path, original_dir: Path) -> bool:
    masks_same = compare_masks(app_dir, original_dir)
    app = pd.read_csv(app_dir / APP_RADIOMICS)
    original = pd.read_csv(original_dir / ORIGINAL_RADIOMICS)
    original = original[original["Segmentation Type"] == "Averaged"]

    app = app.set_index("Segment Label").sort_index()
    original = original.set_index("Segment Label").sort_index()

    missing = sorted(set(original.columns) - set(app.columns))
    extra = sorted(set(app.columns) - set(original.columns))
    print(f"Rows: app {len(app)}, original {len(original)}")
    print(f"Columns only in original: {missing or 'none'}")
    print(f"Columns only in app: {extra or 'none'}")

    worst = []
    for column in sorted(set(app.columns) & set(original.columns)):
        a = pd.to_numeric(app[column], errors="coerce")
        b = pd.to_numeric(original[column], errors="coerce")
        if a.isna().all() and b.isna().all():
            same = (app[column].astype(str) == original[column].astype(str)).all()
            if not same:
                worst.append((float("inf"), column))
            continue
        both = a.notna() & b.notna()
        if (a.isna() != b.isna()).any():
            worst.append((float("inf"), column))
            continue
        rel = (np.abs(a[both] - b[both]) / np.maximum(np.abs(b[both]), 1e-12)).max()
        worst.append((float(rel), column))

    worst.sort(reverse=True)
    bad = [(r, c) for r, c in worst if r > 1e-6]
    print(f"Compared {len(worst)} columns; {len(bad)} differ by more than 1e-6.")
    for rel, column in bad[:20]:
        print(f"  {column}: largest relative difference {rel:.3g}")
    same = masks_same and not bad and not missing
    print("RESULT:", "SAME" if same else "DIFFERENT")
    return same


if __name__ == "__main__":
    main()
