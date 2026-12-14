"""Background work for the window: finding series, processing them, loading results."""

import multiprocessing
import queue as queue_module
import shutil
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from ..engine.discovery import SeriesRecord, discover_series
from ..engine.results import remove_empty_parents
from ..engine.settings import PipelineSettings
from ..engine.worker import partial_dir, worker_main
from .loading import build_meshes, load_view


def kill_process_tree(pid: int) -> None:
    """Stop a process and every process it started (the radiomics helpers)."""
    try:
        import psutil

        parent = psutil.Process(pid)
        for child in parent.children(recursive=True):
            child.kill()
        parent.kill()
    except Exception:
        pass


class DiscoverWorker(QThread):
    """Reads DICOM headers to find the CT series of one or more patient folders."""
    progress = Signal(str)
    found = Signal(object)  # list[SeriesRecord]

    def __init__(self, patient_dirs: list[Path]):
        super().__init__()
        self.patient_dirs = patient_dirs
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        records: list[SeriesRecord] = []
        for i, folder in enumerate(self.patient_dirs, start=1):
            if self._stop:
                break
            prefix = f"[{i}/{len(self.patient_dirs)}] " if len(self.patient_dirs) > 1 else ""
            self.progress.emit(f"{prefix}Reading {folder.name}…")
            try:
                records += discover_series(
                    folder,
                    progress=lambda n, p=prefix, f=folder: self.progress.emit(f"{p}Reading {f.name}: {n} files…"),
                    should_stop=lambda: self._stop,
                )
            except Exception:
                self.progress.emit(f"Could not read {folder}:\n{traceback.format_exc()}")
        self.found.emit(records)


class RunWorker(QThread):
    """Processes a batch of series in one worker process (the model loads once).

    If the worker process dies (for example, out of memory), the series it was on
    is marked failed and a new worker continues with the rest.
    """
    series_started = Signal(object)                 # key
    progress = Signal(object, int, str)             # key, percent, message
    series_finished = Signal(object, str, object)   # key, "done"/"failed"/"cancelled", folder+timings or error

    def __init__(self, jobs: list[tuple[object, SeriesRecord, Path]], settings: PipelineSettings, results_root: Path):
        super().__init__()
        self.jobs = jobs
        self.results_root = results_root
        self.settings = settings
        self._cancel = False
        self.context = multiprocessing.get_context("spawn")

    def cancel(self):
        self._cancel = True

    def run(self):
        remaining = list(self.jobs)
        while remaining:
            remaining = self._run_batch(remaining)

    def _run_batch(self, jobs):
        """Run `jobs` in one worker process. Returns the jobs still to do if the worker died."""
        job_queue, messages = self.context.Queue(), self.context.Queue()
        process = self.context.Process(target=worker_main, args=(job_queue, messages, self.settings))
        process.start()
        for key, record, final_dir in jobs:
            job_queue.put((key, record, str(final_dir)))
        job_queue.put(None)

        pending = [job[0] for job in jobs]
        folders = {job[0]: job[2] for job in jobs}
        started = set()
        while pending:
            current = pending[0]
            if current not in started:
                started.add(current)
                self.series_started.emit(current)
            if self._cancel:
                kill_process_tree(process.pid)
                process.join(10)
                time.sleep(0.5)  # let Windows release the files
                shutil.rmtree(partial_dir(folders[current]), ignore_errors=True)
                remove_empty_parents(partial_dir(folders[current]), self.results_root)
                for key in pending:
                    self.series_finished.emit(key, "cancelled", None)
                return []
            try:
                message = messages.get(timeout=0.2)
            except queue_module.Empty:
                if process.is_alive():
                    continue
                try:  # read anything sent just before the process ended
                    message = messages.get(timeout=1)
                except queue_module.Empty:
                    self.series_finished.emit(current, "failed", (
                        f"The processing stopped unexpectedly (exit code {process.exitcode}). "
                        f"The computer may have run out of memory.\nLog: {partial_dir(folders[current])}"))
                    pending.pop(0)
                    rest = [job for job in jobs if job[0] in pending]
                    return rest  # a new worker continues with these
            kind, key = message[0], message[1]
            if kind == "progress":
                self.progress.emit(key, message[2], message[3])
            elif kind in ("done", "failed"):
                payload = (message[2], message[3]) if kind == "done" else message[2]
                self.series_finished.emit(key, kind, payload)
                if key in pending:
                    pending.remove(key)
        process.join(30)
        if process.is_alive():
            kill_process_tree(process.pid)
        return []


class LoadWorker(QThread):
    """Loads a finished series for the slice viewer."""
    loaded = Signal(object, object, str)  # key, CaseView or None, error

    def __init__(self, key, folder: Path):
        super().__init__()
        self.key, self.folder = key, folder

    def run(self):
        try:
            self.loaded.emit(self.key, load_view(self.folder), "")
        except Exception:
            self.loaded.emit(self.key, None, traceback.format_exc())


class MeshWorker(QThread):
    """Builds the 3D surfaces of a loaded series (only when the 3D tab is opened)."""
    built = Signal(object, object, str)  # key, list[Mesh] or None, error

    def __init__(self, key, view):
        super().__init__()
        self.key, self.view = key, view

    def run(self):
        try:
            self.built.emit(self.key, build_meshes(self.view), "")
        except Exception:
            self.built.emit(self.key, None, traceback.format_exc())
