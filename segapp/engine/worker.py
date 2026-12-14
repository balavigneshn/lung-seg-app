"""The processing worker: one separate process for a whole batch of series.

The app starts `worker_main` in a child process and sends it series one at a
time. Keeping one process for the batch means PyTorch and the lungmask model
load once, not once per series. If the worker crashes (for example, out of
memory) the app keeps running, and Cancel stops it (and its helpers) at once.

Each series is written to a "<name>.partial" folder and renamed to its final
name only when every step succeeded, so a results folder is never half-written.
"""

import faulthandler
import logging
import os
import shutil
import sys
import traceback
from pathlib import Path

from .discovery import SeriesRecord
from .pipeline import LOG_FILE
from .settings import PipelineSettings, app_data_dir

PARTIAL_SUFFIX = ".partial"
MAX_PARALLEL_CLASSES = 5  # one helper per density class


def partial_dir(final_dir: Path) -> Path:
    return final_dir.with_name(final_dir.name + PARTIAL_SUFFIX)


def parallel_helpers(record: SeriesRecord) -> int:
    """How many radiomics helper processes this PC can run for this series (1 = no helpers).

    Limited by CPU cores and by free memory, so slow or small laptops are not overloaded.
    """
    try:
        import psutil

        cores = psutil.cpu_count(logical=False) or os.cpu_count() or 1
        free = psutil.virtual_memory().available
    except Exception:
        return 1
    try:
        voxels = int(record.tags.get("Rows", 512)) * int(record.tags.get("Columns", 512)) * max(1, len(record.files))
    except ValueError:
        voxels = 512 * 512 * max(1, len(record.files))
    per_helper = 400 * 2**20 + voxels * 24  # base process + image, mask and wavelet copies (estimate)
    by_memory = int(free * 0.6 // per_helper)
    return max(1, min(MAX_PARALLEL_CLASSES, cores, by_memory))


def move_to_trash(path: Path) -> None:
    """Move a file or folder to the Recycle Bin; delete it only if that is impossible."""
    try:
        from PySide6.QtCore import QFile

        result = QFile.moveToTrash(str(path))
        if (result[0] if isinstance(result, tuple) else bool(result)) or not path.exists():
            return
    except Exception:
        pass
    shutil.rmtree(path) if path.is_dir() else path.unlink()


def worker_main(jobs, messages, settings: PipelineSettings) -> None:
    """Process series from `jobs` until it sends None. Reports through `messages`."""
    crash_file = open(app_data_dir() / "worker_crash.log", "a", encoding="utf-8")
    faulthandler.enable(crash_file)  # records hard crashes that Python cannot catch
    # The built app has no console; keep library prints out of the void.
    sys.stdout = sys.stderr = open(os.devnull, "w")
    while True:
        job = jobs.get()
        if job is None:
            break
        key, record, final_dir = job
        run_one(key, record, Path(final_dir), settings, messages)


def run_one(key, record: SeriesRecord, final_dir: Path, settings: PipelineSettings, messages) -> None:
    work_dir = partial_dir(final_dir)
    if work_dir.exists():
        shutil.rmtree(work_dir)
    (work_dir / Path(LOG_FILE).parent).mkdir(parents=True)

    handler = logging.FileHandler(work_dir / LOG_FILE, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    log = logging.getLogger("segapp.worker")

    executor = None
    try:
        from .pipeline import process_series

        helpers = parallel_helpers(record)
        log.info("Processing %s | %s | radiomics helpers: %d", record.patient_id, record.uid, helpers)
        if helpers > 1:
            import multiprocessing
            from concurrent.futures import ProcessPoolExecutor

            executor = ProcessPoolExecutor(max_workers=helpers, mp_context=multiprocessing.get_context("spawn"))
        timings = process_series(record, work_dir, settings,
                                 lambda pct, msg: messages.put(("progress", key, pct, msg)), executor)
    except BaseException:
        log.error("SERIES FAILED\n%s", traceback.format_exc())
        messages.put(("failed", key, traceback.format_exc()))
        return
    finally:
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)
        root.removeHandler(handler)
        handler.close()

    try:
        if final_dir.exists():
            move_to_trash(final_dir)  # re-run: the old results go to the Recycle Bin
        work_dir.rename(final_dir)
    except OSError:
        messages.put(("failed", key, f"Could not move the results into place:\n{traceback.format_exc()}"))
        return
    messages.put(("done", key, str(final_dir), timings))
