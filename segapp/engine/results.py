"""Where results live on disk, finding them again, and the combined tables.

Layout: the results folder copies the input folder names, e.g.
    <results folder>/Patient001/PAT00001/STD00001/SER00001/
        CT.nii.gz, lung_mask.nii.gz, segmentation.nii.gz,
        summary.csv, radiomics.csv, details/...
    <results folder>/all_summary.csv      every series' volumes
    <results folder>/all_radiomics.csv    every series' radiomics
    <results folder>/series_manifest.csv  every series and its status
"""

import csv
import json
import os
from pathlib import Path

from .discovery import SeriesRecord, safe_name
from .pipeline import METADATA_FILE, QC_FILE, RADIOMICS_FILE, REQUIRED_FILES, SUMMARY_FILE, TIMINGS_FILE

MANIFEST_FILE = "series_manifest.csv"
ALL_SUMMARY_FILE = "all_summary.csv"
ALL_RADIOMICS_FILE = "all_radiomics.csv"
PARTIAL_SUFFIX = ".partial"


def series_dir(results_root: Path, record: SeriesRecord) -> Path:
    return Path(results_root).joinpath(*record.output_parts)


def is_complete(folder: Path) -> bool:
    return all((folder / name).is_file() and (folder / name).stat().st_size > 0 for name in REQUIRED_FILES)


def read_metadata(folder: Path) -> dict:
    return json.loads((folder / METADATA_FILE).read_text(encoding="utf-8"))


def read_json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def read_qc_warnings(folder: Path) -> list[str]:
    return list(read_json(folder / QC_FILE).get("warnings", []))


def read_timings(folder: Path) -> dict:
    return read_json(folder / TIMINGS_FILE)


def avoid_conflict(results_root: Path, record: SeriesRecord) -> None:
    """If the results folder already holds a different series, give this one its own folder."""
    folder = series_dir(results_root, record)
    if not (folder / METADATA_FILE).is_file():
        return
    try:
        uid = read_metadata(folder).get("series_uid")
    except (OSError, ValueError):
        return
    if uid != record.uid:
        record.output_parts = [*record.output_parts[:-1],
                               f"{record.output_parts[-1]}_{safe_name(record.uid[-8:])}"]


def scan_results(results_root: Path) -> list[Path]:
    """Finished series folders anywhere under a results folder."""
    root = Path(results_root)
    if not root.is_dir():
        return []
    found = []
    for meta in root.rglob(Path(METADATA_FILE).name):
        folder = meta.parent.parent
        if meta.parent.name != Path(METADATA_FILE).parent.name:
            continue
        if any(part.endswith(PARTIAL_SUFFIX) for part in folder.relative_to(root).parts):
            continue
        if is_complete(folder):
            found.append(folder)
    return sorted(found)


def remove_empty_parents(folder: Path, results_root: Path) -> None:
    """After deleting a series, remove the folders above it that are now empty."""
    root = Path(results_root).resolve()
    parent = Path(folder).resolve().parent
    while parent != root and root in parent.parents:
        try:
            parent.rmdir()  # only succeeds when empty
        except OSError:
            break
        parent = parent.parent


def _write_csv_atomic(path: Path, columns: list[str], rows: list[dict]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:  # -sig: Excel shows non-English text right
        writer = csv.DictWriter(f, fieldnames=columns, restval="", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)  # fails if the file is open in Excel; the caller reports that


def write_combined_tables(results_root: Path, folders: list[Path]) -> None:
    """all_summary.csv and all_radiomics.csv: every finished series in one table each."""
    root = Path(results_root)
    for file_name, out_name in ((SUMMARY_FILE, ALL_SUMMARY_FILE), (RADIOMICS_FILE, ALL_RADIOMICS_FILE)):
        columns, rows = ["Results Folder"], []
        for folder in sorted(folders):
            try:
                with open(folder / file_name, newline="", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    file_rows = list(reader)
                    file_columns = list(reader.fieldnames or [])
            except OSError:
                continue
            relative = folder.relative_to(root).as_posix()
            if file_name == SUMMARY_FILE:
                meta = {}
                try:
                    meta = read_metadata(folder)
                except (OSError, ValueError):
                    pass
                extra = {"Patient ID": meta.get("patient_id", ""), "Acquisition Date": meta.get("acquisition_date", ""),
                         "Series Description": meta.get("series_description", "")}
            else:
                extra = {}
            for column in [*extra, *file_columns]:
                if column not in columns:
                    columns.append(column)
            rows += [{"Results Folder": relative, **extra, **row} for row in file_rows]
        _write_csv_atomic(root / out_name, columns, rows)


def write_manifest(results_root: Path, rows: list[dict]) -> None:
    columns = ["Patient ID", "Results Folder", "Series UID", "Acquisition Date", "Series Description",
               "Protocol", "Series Number", "Kernel", "Slices", "Status", "QC Warnings", "Minutes", "Error"]
    _write_csv_atomic(Path(results_root) / MANIFEST_FILE, columns, rows)
