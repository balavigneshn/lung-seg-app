"""Speed test: process one series of one patient and show how long each step took.

    python tools/speed_test.py ["<patient folder>"]

Without a folder, a folder picker opens. The results go to a temporary folder
that is deleted afterwards; a summary is saved to speed_test_result.txt.
"""

import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

STEP_NAMES = {
    "read_dicom": "Read DICOM",
    "load_lung_model": "Load lung model",
    "lungmask": "Find the lungs (lungmask)",
    "density_classes": "Density classes + save",
    "radiomics": "Radiomics",
    "total": "TOTAL",
}


def pick_folder() -> Path | None:
    from PySide6.QtWidgets import QApplication, QFileDialog

    global _app  # kept alive while the dialog is open
    _app = QApplication.instance() or QApplication(sys.argv)
    folder = QFileDialog.getExistingDirectory(None, "Speed test: choose ONE patient's folder")
    return Path(folder) if folder else None


def system_info() -> str:
    try:
        import psutil
        ram = f"{psutil.virtual_memory().total / 2**30:.1f} GB RAM ({psutil.virtual_memory().available / 2**30:.1f} GB free)"
        cores = f"{psutil.cpu_count(logical=False)} cores / {psutil.cpu_count()} threads"
    except Exception:
        ram, cores = "RAM unknown", "cores unknown"
    return f"{platform.platform()} | {platform.processor() or 'CPU unknown'} | {cores} | {ram}"


def main():
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    from segapp.engine.discovery import assign_output_dirs, discover_series, is_plausible_ct
    from segapp.engine.pipeline import process_series
    from segapp.engine.settings import PipelineSettings
    from segapp.engine.worker import parallel_helpers

    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else pick_folder()
    if folder is None:
        print("No folder chosen.")
        return
    settings = PipelineSettings()
    print(f"Reading {folder} …")
    records = [r for r in discover_series(folder) if is_plausible_ct(r, settings)]
    if not records:
        print("No CT series found in that folder.")
        return
    assign_output_dirs(records)
    record = max(records, key=lambda r: len(r.files))
    helpers = parallel_helpers(record)
    print(f"Series: {record.output_dir} ({len(record.files)} slices) | radiomics helpers: {helpers}")

    out = Path(tempfile.mkdtemp(prefix="segapp_speed_"))
    executor = None
    try:
        if helpers > 1:
            executor = ProcessPoolExecutor(max_workers=helpers, mp_context=multiprocessing.get_context("spawn"))
        def progress(pct, msg):
            print(f"  {pct:3d}%  {msg}", flush=True)

        timings = process_series(record, out / "series", settings, progress, executor)
    finally:
        if executor is not None:
            executor.shutdown(wait=True)
        shutil.rmtree(out, ignore_errors=True)

    lines = [f"Speed test {time.strftime('%Y-%m-%d %H:%M')}", system_info(),
             f"Series: {record.output_dir} ({len(record.files)} slices), radiomics helpers: {helpers}", ""]
    for key, name in STEP_NAMES.items():
        seconds = timings.get(key, 0)
        lines.append(f"  {name:28s} {seconds:7.1f} s")
    text = "\n".join(lines)
    print("\n" + text)
    (ROOT / "speed_test_result.txt").write_text(text + "\n", encoding="utf-8")
    print(f"\nSaved to {ROOT / 'speed_test_result.txt'}. Please send this file.")


if __name__ == "__main__":
    main()
