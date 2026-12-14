"""Write synthetic chest-CT DICOM series for trying the app without patient data.

    uv run python tools/make_sample_dicom.py sample_data --cases 3

Each patient folder gets one chest series (a body-shaped cylinder with two
lung-shaped air regions, vessels, a low-density patch, a ground-glass patch
and a consolidation patch) plus a 2-image scout that the app must skip.
It is not anatomy.
"""

import argparse
import time
from pathlib import Path

import numpy as np
import SimpleITK as sitk


def make_volume(rng: np.random.Generator, size=(256, 256, 100), spacing=(1.4, 1.4, 2.5)) -> np.ndarray:
    nx, ny, nz = size
    z, y, x = np.meshgrid(
        np.arange(nz) * spacing[2], np.arange(ny) * spacing[1], np.arange(nx) * spacing[0], indexing="ij"
    )
    cx, cy, cz = nx * spacing[0] / 2, ny * spacing[1] / 2, nz * spacing[2] / 2

    hu = np.full(x.shape, -1000.0)
    body = ((x - cx) / 160) ** 2 + ((y - cy) / 110) ** 2 < 1
    hu[body] = 40

    # LPS: larger x is the patient's left. The left lung is a little smaller.
    for side, scale in ((-1, 1.0), (1, 0.9)):
        lx = cx + side * 70
        lung = (((x - lx) / (55 * scale)) ** 2 + ((y - cy + 5) / 75) ** 2 + ((z - cz) / (140 * scale)) ** 2) < 1
        hu[lung] = -850
    lungs = hu == -850

    for _ in range(12):
        vx, vy = cx + rng.uniform(-110, 110), cy + rng.uniform(-60, 60)
        vessel = ((x - vx) ** 2 + (y - vy) ** 2 < rng.uniform(4, 16)) & lungs
        hu[vessel] = 40

    ex, ey, ez = cx + rng.choice([-1, 1]) * 70, cy + rng.uniform(-30, 30), cz + rng.uniform(-60, 60)
    emphysema = ((x - ex) ** 2 + (y - ey) ** 2 + (z - ez) ** 2 < rng.uniform(15, 30) ** 2) & lungs
    hu[emphysema] = -975

    # Ground-glass and consolidation patches in the other lung.
    gx = cx - (ex - cx)
    ggo = ((x - gx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2 < 25 ** 2) & lungs
    hu[ggo] = -600
    cons = ((x - gx) ** 2 + (y - cy - 35) ** 2 + (z - cz + 40) ** 2 < 15 ** 2) & lungs
    hu[cons] = -250

    hu += rng.normal(0, 20, hu.shape)
    return np.clip(hu, -1024, 3000).astype(np.int16)


def write_series(volume: np.ndarray, spacing, folder: Path, patient: str,
                 series_no: int = 2, description: str = "Synthetic chest CT",
                 image_type: str = "ORIGINAL\\PRIMARY\\AXIAL") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    image = sitk.GetImageFromArray(volume)
    image.SetSpacing(spacing)

    uid_root = "1.2.826.0.1.3680043.2.1125." + time.strftime("%Y%m%d%H%M%S")
    study_uid, series_uid = f"{uid_root}.1.{int(patient[-2:])}", f"{uid_root}.{series_no}.{int(patient[-2:])}"
    writer = sitk.ImageFileWriter()
    writer.KeepOriginalImageUIDOn()
    for k in range(image.GetDepth()):
        sl = image[:, :, k]
        tags = {
            "0008|0060": "CT",
            "0008|0008": image_type,
            "0008|0020": "20260115",
            "0008|0022": "20260115",
            "0020|0011": str(series_no),
            "0010|0010": patient,
            "0010|0020": patient,
            "0020|000d": study_uid,
            "0020|000e": series_uid,
            "0008|0018": f"{series_uid}.{k + 1}",
            "0008|103e": description,
            "0020|0013": str(k + 1),
            "0020|0032": "\\".join(map(str, image.TransformIndexToPhysicalPoint((0, 0, k)))),
            "0020|0037": "1\\0\\0\\0\\1\\0",
            "0018|0050": str(spacing[2]),
            "0028|1050": "-600",
            "0028|1051": "1500",
        }
        for tag, value in tags.items():
            sl.SetMetaData(tag, value)
        writer.SetFileName(str(folder / f"S{series_no}_IM{k + 1:04d}.dcm"))
        writer.Execute(sl)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path, help="folder to create the cases in")
    parser.add_argument("--cases", type=int, default=3)
    parser.add_argument("--small", action="store_true", help="fewer slices, for quick tests")
    args = parser.parse_args()

    spacing = (1.4, 1.4, 2.5)
    for i in range(1, args.cases + 1):
        patient = f"PHANTOM_{i:02d}"
        size = (256, 256, 60) if args.small else (256, 256, 100)
        volume = make_volume(np.random.default_rng(i), size=size, spacing=spacing)
        # Same layout as a CD export: patient / PAT / STD / SER.
        study = args.out / patient / "PAT00001" / "STD00001"
        write_series(volume, spacing, study / "SER00001", patient)
        # A scout: too few images and LOCALIZER image type, so it must be skipped.
        write_series(volume[:2], spacing, study / "SER00002", patient, series_no=1,
                     description="Topogram", image_type="ORIGINAL\\PRIMARY\\LOCALIZER")
        print(f"wrote {args.out / patient}")


if __name__ == "__main__":
    main()
