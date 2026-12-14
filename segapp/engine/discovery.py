"""Finding CT series in DICOM folders and naming their result folders.

Ported from Automated.py (discover_series, is_plausible_ct,
ordered_series_files). The logic is unchanged; the series record is now a
plain dataclass so it can be sent to the worker process.
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pydicom
import SimpleITK as sitk

from .settings import PipelineSettings

HEADER_TAGS = [
    "Modality", "SeriesInstanceUID", "StudyInstanceUID", "SeriesDescription",
    "ProtocolName", "SeriesNumber", "AcquisitionDate", "StudyDate", "ImageType",
    "Rows", "Columns", "SliceThickness", "PixelSpacing", "ConvolutionKernel",
    "SOPInstanceUID",
]


@dataclass
class SeriesRecord:
    """One CT series of one patient."""
    patient_id: str            # the patient folder name, as in the original script
    patient_dir: str
    uid: str
    files: list[str] = field(default_factory=list)
    directories: list[str] = field(default_factory=list)
    tags: dict[str, str] = field(default_factory=dict)  # header values of one sample file
    # Where its results go, relative to the results folder. Copies the input
    # folder names, starting with the patient folder (see assign_output_dirs).
    output_parts: list[str] = field(default_factory=list)

    @property
    def output_dir(self) -> str:
        return "/".join(self.output_parts)

    @property
    def acquisition_date(self) -> str:
        date = self.tags.get("AcquisitionDate", "Unknown")
        return date if date != "Unknown" else self.tags.get("StudyDate", "Unknown")

    @property
    def description(self) -> str:
        return self.tags.get("SeriesDescription", "Unknown")

    @property
    def series_number(self) -> str:
        return self.tags.get("SeriesNumber", "Unknown")

    def metadata(self) -> dict:
        """The same fields the original script wrote to series_metadata.json."""
        return {
            "patient_id": self.patient_id,
            "series_uid": self.uid,
            "acquisition_date": self.acquisition_date,
            "series_description": self.description,
            "series_number": self.series_number,
            "kernel": self.tags.get("ConvolutionKernel", "Unknown"),
            "protocol": self.tags.get("ProtocolName", "Unknown"),
            "study_uid": self.tags.get("StudyInstanceUID", "Unknown"),
            "slice_count": len(self.files),
            "source_folder": self.patient_dir,
            "source_directories": sorted(self.directories),
            "output_dir": self.output_dir,
        }


# ------------------------------------------------------------------
# Helpers (unchanged from the original script)
# ------------------------------------------------------------------

def safe_name(value, max_len=70):
    """Convert a string into a Windows-safe folder name."""
    value = str(value or "Unknown").strip()
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value)
    value = re.sub(r"\s+", "_", value)
    value = value.strip(" ._")
    return (value or "Unknown")[:max_len]


def get_tag(ds, name, default="Unknown"):
    value = getattr(ds, name, default)
    if value is None or str(value).strip() == "":
        return default
    if isinstance(value, (list, tuple)):
        return "\\".join(str(x) for x in value)
    return str(value)


def input_parts(record: SeriesRecord) -> list[str]:
    """The series' input folder, from the patient folder down, e.g. ['Patient001', 'PAT00001', 'STD00001', 'SER00001']."""
    patient_dir = Path(record.patient_dir)
    common = Path(os.path.commonpath(record.directories)) if record.directories else patient_dir
    try:
        relative = common.relative_to(patient_dir)
    except ValueError:
        relative = Path()
    return [patient_dir.name, *relative.parts]


def assign_output_dirs(records: list[SeriesRecord]) -> None:
    """Give each series a results folder that copies its input folder names.

    Two series in the same input folder get one subfolder each (Series_<number>),
    and a series folder is never placed inside another series' folder.
    """
    for record in records:
        record.output_parts = input_parts(record)

    def add_series_level(record):
        name = f"Series_{safe_name(record.series_number, 10)}"
        if record.output_parts[-1] != name:
            record.output_parts = [*record.output_parts, name]

    for _ in range(3):  # a second pass settles series that became nested by the first
        groups: dict[tuple, list[SeriesRecord]] = {}
        for record in records:
            groups.setdefault(tuple(record.output_parts), []).append(record)
        for group in groups.values():
            if len(group) > 1:
                for record in group:
                    add_series_level(record)
        paths = {tuple(r.output_parts) for r in records}
        for record in records:
            mine = tuple(record.output_parts)
            if any(len(other) > len(mine) and other[:len(mine)] == mine for other in paths):
                add_series_level(record)
    # Same number twice in one folder (rare): keep them apart with the UID end.
    seen: dict[tuple, SeriesRecord] = {}
    for record in records:
        key = tuple(record.output_parts)
        if key in seen:
            record.output_parts = [*record.output_parts[:-1], f"{record.output_parts[-1]}_{safe_name(record.uid[-8:])}"]
        seen[tuple(record.output_parts)] = record


def series_folder_name(record: SeriesRecord) -> str:
    return (
        f"Series_{safe_name(record.series_number, 10)}_"
        f"{safe_name(record.acquisition_date, 12)}_"
        f"{safe_name(record.description, 25)}_"
        f"{safe_name(record.uid[-12:], 12)}"
    )


def patient_folder_name(patient_id: str) -> str:
    return f"Patient_{safe_name(patient_id)}"


# ------------------------------------------------------------------
# Discovery
# ------------------------------------------------------------------

def discover_series(
    patient_dir: Path,
    patient_id: str | None = None,
    progress: Callable[[int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> list[SeriesRecord]:
    """Every CT series under `patient_dir`. `progress(n)` is called with the number of files read."""
    patient_dir = Path(patient_dir)
    patient_id = patient_id or patient_dir.name
    found: dict[str, dict] = {}

    for count, path in enumerate(patient_dir.rglob("*"), start=1):
        if should_stop and should_stop():
            break
        if progress and count % 200 == 0:
            progress(count)
        if not path.is_file():
            continue
        try:
            ds = pydicom.dcmread(str(path), stop_before_pixels=True, force=True, specific_tags=HEADER_TAGS)
        except Exception:
            continue
        if str(getattr(ds, "Modality", "")).upper() != "CT":
            continue
        uid = getattr(ds, "SeriesInstanceUID", None)
        if not uid:
            continue
        uid = str(uid)
        if uid not in found:
            found[uid] = {"files": [], "directories": set(), "sample": ds}
        found[uid]["files"].append(path)
        found[uid]["directories"].add(path.parent)

    records = []
    for uid, item in found.items():
        ds = item["sample"]
        tags = {name: get_tag(ds, name) for name in HEADER_TAGS}
        records.append(SeriesRecord(
            patient_id=patient_id,
            patient_dir=str(patient_dir),
            uid=uid,
            files=[str(p) for p in sorted(set(item["files"]))],
            directories=sorted(str(d) for d in item["directories"]),
            tags=tags,
        ))
    return records


def is_plausible_ct(record: SeriesRecord, settings: PipelineSettings) -> bool:
    """Filter obvious non-diagnostic series. Do not select a single series based on its name."""
    description = record.tags.get("SeriesDescription", "Unknown")
    description = "" if description == "Unknown" else description.lower()
    image_type = record.tags.get("ImageType", "Unknown")
    image_type = "" if image_type == "Unknown" else image_type.lower()

    if "dose info" in description or "dose_info" in image_type:
        return False
    if "localizer" in description or "scout" in description:
        return False
    if "localizer" in image_type or "scout" in image_type:
        return False
    if len(record.files) < settings.min_slices:
        return False

    def as_int(name):
        try:
            return int(record.tags.get(name, "0"))
        except ValueError:
            return 0

    if as_int("Rows") < settings.min_matrix or as_int("Columns") < settings.min_matrix:
        return False
    return True


def ordered_series_files(record: SeriesRecord) -> list[str]:
    """Use SimpleITK/GDCM ordering where possible. Otherwise sort by physical slice position."""
    if len(record.directories) == 1:
        directory = record.directories[0]
        try:
            for series_id in sitk.ImageSeriesReader.GetGDCMSeriesIDs(directory) or []:
                filenames = sitk.ImageSeriesReader.GetGDCMSeriesFileNames(directory, series_id)
                if not filenames:
                    continue
                try:
                    ds0 = pydicom.dcmread(filenames[0], stop_before_pixels=True, force=True)
                    if str(getattr(ds0, "SeriesInstanceUID", "")) == record.uid:
                        return list(filenames)
                except Exception:
                    pass
        except Exception:
            pass

    def sort_key(path):
        try:
            ds = pydicom.dcmread(
                str(path), stop_before_pixels=True, force=True,
                specific_tags=["ImagePositionPatient", "InstanceNumber"],
            )
            position = getattr(ds, "ImagePositionPatient", None)
            instance = int(getattr(ds, "InstanceNumber", 0) or 0)
            if position is not None and len(position) >= 3:
                return (0, float(position[2]), instance)
            return (1, instance, str(path))
        except Exception:
            return (2, 0, str(path))

    return [str(p) for p in sorted(record.files, key=sort_key)]
