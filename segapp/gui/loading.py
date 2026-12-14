"""Loading a finished series for display, and building its 3D surfaces on demand."""

import csv
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyqtgraph as pg
import SimpleITK as sitk

from ..engine.pipeline import CT_FILE, LUNG_MASK_FILE, SEGMENTATION_FILE

# Longest edge (in voxels) of the volume used to build 3D surfaces.
MESH_MAX_SIZE = 128

# Mesh label used for the outer lung surface (from the lung mask, not a density class).
LUNG_SHELL = 0


@dataclass
class Mesh:
    label: int            # density class 1-5, or LUNG_SHELL
    vertices: np.ndarray  # (n, 3) in mm, x/y/z in LPS
    faces: np.ndarray     # (m, 3) vertex indices


@dataclass
class CaseView:
    """What the viewers need, in LPS orientation. Arrays are (z, y, x) views of the images (no copies)."""
    ct_img: sitk.Image
    mask_img: sitk.Image
    lung_img: sitk.Image
    meshes: list[Mesh] | None = field(default=None)  # built only when the 3D tab is opened

    @property
    def image(self) -> np.ndarray:
        return sitk.GetArrayViewFromImage(self.ct_img)

    @property
    def mask(self) -> np.ndarray:
        return sitk.GetArrayViewFromImage(self.mask_img)

    @property
    def spacing(self) -> tuple[float, float, float]:
        return self.ct_img.GetSpacing()


def load_view(folder: Path) -> CaseView:
    image = sitk.DICOMOrient(sitk.ReadImage(str(folder / CT_FILE)), "LPS")

    def on_image_grid(name):
        # Put each mask on the image grid in case it was saved differently.
        mask = sitk.DICOMOrient(sitk.ReadImage(str(folder / name)), "LPS")
        return sitk.Resample(mask, image, sitk.Transform(), sitk.sitkNearestNeighbor, 0, sitk.sitkUInt8)

    return CaseView(ct_img=image, mask_img=on_image_grid(SEGMENTATION_FILE), lung_img=on_image_grid(LUNG_MASK_FILE))


def build_meshes(view: CaseView) -> list[Mesh]:
    return _build_meshes(view.lung_img > 0, [LUNG_SHELL]) + _build_meshes(view.mask_img, None)


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def _build_meshes(mask: sitk.Image, labels: list[int] | None) -> list[Mesh]:
    """Surfaces for each label in `mask`. With `labels` given, the mask is binary and gets those labels."""
    shrink = max(1, int(np.ceil(max(mask.GetSize()) / MESH_MAX_SIZE)))
    if labels is None:
        values = np.unique(sitk.GetArrayViewFromImage(mask))
        pairs = [(int(v), mask == int(v)) for v in values if v > 0]
    else:
        pairs = [(labels[0], mask)]
    meshes = []
    for label, binary in pairs:
        binary = sitk.Shrink(sitk.Cast(binary, sitk.sitkFloat32), [shrink] * 3)
        # Pad so surfaces touching the volume edge are closed.
        binary = sitk.ConstantPad(binary, [1, 1, 1], [1, 1, 1], 0.0)
        smooth = sitk.SmoothingRecursiveGaussian(binary, sigma=float(min(binary.GetSpacing())))
        vertices, faces = pg.isosurface(sitk.GetArrayFromImage(smooth), 0.5)
        if len(faces) == 0:
            continue
        # isosurface returns (z, y, x) indices; convert to physical x, y, z.
        xyz = vertices[:, ::-1] * np.array(smooth.GetSpacing()) + np.array(smooth.GetOrigin())
        meshes.append(Mesh(label, xyz.astype(np.float32), faces))
    return meshes
