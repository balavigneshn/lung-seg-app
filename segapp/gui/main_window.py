"""Main window: "To process" and "Results" lists, slice viewer, 3D view and tables."""

import json
import sys
import time
import traceback
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QFile, QSettings, Qt, QUrl
from PySide6.QtGui import QAction, QBrush, QColor, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSplitter, QStackedWidget, QTabWidget, QToolBar,
    QSplitterHandle, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import __version__
from ..engine.discovery import SeriesRecord, assign_output_dirs, is_plausible_ct
from ..engine.pipeline import RADIOMICS_FILE, SUMMARY_FILE
from ..engine.results import (
    avoid_conflict, is_complete, read_metadata, read_qc_warnings, read_timings, remove_empty_parents, scan_results,
    series_dir, write_combined_tables, write_manifest,
)
from ..engine.settings import PipelineSettings
from .charts import ClassBar
from .dialogs import AddPatientsDialog
from .icons import app_icon, icon, icon_white
from .loading import read_csv
from .style import STATUS_ROLE, StatusPillDelegate, apply_theme, qc_text
from .tables import TablePanel
from .viewers import MeshViewer, SliceViewer
from .workers import DiscoverWorker, LoadWorker, MeshWorker, RunWorker

APP_TITLE = "Lung Density Segmentation"
VIEW_CACHE_SIZE = 2  # finished series kept in memory for quick switching

Key = tuple[str, str]  # (patient id, series UID)

# Series cleared from the Results list (files untouched) are remembered in this file in the results folder.
CLEARED_FILE = ".app_cleared_from_list.json"


@dataclass
class Case:
    """One CT series of one patient."""
    patient_id: str
    uid: str
    metadata: dict
    record: SeriesRecord | None = None  # None when only its results are known
    folder: Path | None = None          # results folder, once finished
    status: str = "Waiting"             # Waiting, Running, Done, Failed
    percent: int = 0
    error: str = ""
    warnings: list[str] = field(default_factory=list)
    minutes: float | None = None
    cleared: bool = False               # hidden from the Results list; its files are untouched

    @property
    def key(self) -> Key:
        return (self.patient_id, self.uid)

    @property
    def output_dir(self) -> str:
        if self.record is not None and self.record.output_parts:
            return self.record.output_dir
        return self.metadata.get("output_dir", "")

    @property
    def folder_path(self) -> str:
        """The series' folders below the patient folder, e.g. 'PAT00001 › STD00001 › SER00001'."""
        parts = self.output_dir.split("/")[1:]
        return " › ".join(parts) if parts else "(patient folder)"

    @property
    def folder_label(self) -> str:
        """Short form for the list: the last two folders, e.g. 'STD00001 › SER00001'."""
        parts = self.output_dir.split("/")[1:]
        return " › ".join(parts[-2:]) if parts else "(patient folder)"

    @property
    def details(self) -> str:
        m = self.metadata
        date = m.get("acquisition_date", "Unknown")
        if len(date) == 8 and date.isdigit():
            date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
        return f"{date} · {m.get('series_description', 'Unknown')} · series {m.get('series_number', '?')}"

    @property
    def label(self) -> str:
        return f"{self.patient_id} / {self.folder_path}"

    @property
    def shown_status(self) -> str:
        if self.status == "Done" and self.warnings:
            return "Check"
        return self.status

    @property
    def finished(self) -> bool:
        return self.status == "Done" and self.folder is not None


class WelcomePage(QWidget):
    def __init__(self, on_add, on_results):
        super().__init__()
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(96, 96))
        logo.setAlignment(Qt.AlignCenter)
        title = QLabel(f"<div style='font-size:20pt; font-weight:600'>{APP_TITLE}</div>"
                       "<div style='color:#6b7785; margin-top:4px'>Lung density classes and radiomics from chest CT"
                       " · research use only</div>")
        title.setAlignment(Qt.AlignCenter)

        def card(number, heading, text):
            frame = QFrame()
            frame.setObjectName("card")
            frame.setFixedWidth(250)
            badge = QLabel(str(number))
            badge.setObjectName("cardNumber")
            badge.setFixedSize(28, 28)
            badge.setAlignment(Qt.AlignCenter)
            body = QLabel(f"<b>{heading}</b><br><span style='color:#6b7785'>{text}</span>")
            body.setWordWrap(True)
            layout = QVBoxLayout(frame)
            layout.setContentsMargins(16, 16, 16, 16)
            layout.addWidget(badge)
            layout.addWidget(body)
            layout.addStretch(1)
            return frame

        cards = QHBoxLayout()
        cards.addStretch(1)
        cards.addWidget(card(1, "Add patients", "Pick a folder and tick the patients, or drop patient folders here."))
        cards.addWidget(card(2, "Choose a results folder", "Everything is saved there and comes back next time."))
        cards.addWidget(card(3, "Run and review", "Process the patients, then click a series to review it."))
        cards.addStretch(1)

        add = QPushButton(icon_white("add_patients"), "  Add Patients…")
        add.setObjectName("primary")
        add.clicked.connect(on_add)
        results = QPushButton(icon("results"), "  Choose Results Folder…")
        results.clicked.connect(on_results)
        for button in (add, results):
            button.setMinimumHeight(42)
            button.setMinimumWidth(230)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(add)
        buttons.addWidget(results)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addStretch(1)
        layout.addWidget(logo)
        layout.addSpacing(8)
        layout.addWidget(title)
        layout.addSpacing(24)
        layout.addLayout(cards)
        layout.addSpacing(24)
        layout.addLayout(buttons)
        layout.addStretch(2)


class _DividerHandle(QSplitterHandle):
    def __init__(self, orientation, splitter):
        super().__init__(orientation, splitter)
        self.setToolTip("Drag to resize · double-click to hide or show the lists")

    def mouseDoubleClickEvent(self, event):
        self.splitter().toggle_left()


class CollapsibleSplitter(QSplitter):
    """Double-click the divider to hide the lists (the viewer gets the whole window); again to bring them back."""

    def __init__(self, default_left: int):
        super().__init__()
        self.default_left = default_left
        self.setChildrenCollapsible(True)

    def createHandle(self):
        return _DividerHandle(self.orientation(), self)

    def toggle_left(self):
        sizes = self.sizes()
        total = sum(sizes)
        left = 0 if sizes[0] > 0 else min(self.default_left, total // 2)
        self.setSizes([left, total - left])


class CaseTree(QTreeWidget):
    """A patient → series list. Delete key and right-click are handled by the window."""

    def __init__(self, on_delete_key):
        super().__init__()
        self.on_delete_key = on_delete_key
        self.setHeaderLabels(["Patient / series", "Slices", "Status"])
        self.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setUniformRowHeights(True)
        self.setItemDelegateForColumn(2, StatusPillDelegate(self))
        self.header().setStretchLastSection(False)
        self.setIndentation(16)
        self.setColumnHidden(1, True)  # Slices: shown in the tooltip; right-click the header to show the column
        self.header().setContextMenuPolicy(Qt.CustomContextMenu)
        self.header().customContextMenuRequested.connect(self._header_menu)
        self.setTextElideMode(Qt.ElideMiddle)

    def _header_menu(self, pos):
        menu = QMenu(self)
        for column, name in ((1, "Slices"), (2, "Status")):
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(not self.isColumnHidden(column))
            action.toggled.connect(lambda shown, c=column: self.setColumnHidden(c, not shown))
        menu.exec(self.header().mapToGlobal(pos))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete:
            self.on_delete_key()
        else:
            super().keyPressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_TITLE} {__version__} — research use only")
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.settings = PipelineSettings()
        self.prefs = QSettings("SegApp", "LungDensitySegmentation")
        self.cases: dict[Key, Case] = {}
        self.items: dict[Key, QTreeWidgetItem] = {}
        self.results_root: Path | None = None
        self.views: OrderedDict[Key, object] = OrderedDict()
        self.discover_worker: DiscoverWorker | None = None
        self.run_worker: RunWorker | None = None
        self.background: list = []  # load and mesh workers still running
        self.rerun_keys: set[Key] = set()
        self.cancelled = False
        self.home_shown = False  # the start screen was opened with the Home button
        self.batch_keys: list[Key] = []
        self.batch_done = 0
        self.series_started_at: dict[Key, float] = {}
        self.durations: list[float] = []

        self._build_toolbar()
        self._build_body()
        self._build_status_bar()

        saved = self.prefs.value("results_root", "")
        if saved and Path(saved).is_dir():
            self.set_results_root(Path(saved), quiet=True)
        self._refresh_all()

    # --- layout ----------------------------------------------------------

    def _build_toolbar(self):
        toolbar = QToolBar("Main")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toolbar.setIconSize(toolbar.iconSize() * 1.25)
        self.addToolBar(toolbar)

        def action(name, text, slot, tip, shortcut=None):
            a = QAction(icon_white(name) if name == "run" else icon(name), text, self, triggered=slot)
            a.setToolTip(tip + (f"  ({shortcut})" if shortcut else ""))
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            toolbar.addAction(a)
            return a

        self.home_action = action("home", "Home", self.go_home, "Show the start screen. Your lists stay as they are.")
        toolbar.addSeparator()
        self.add_action = action("add_patients", "Add Patients…", self.add_patients,
                                 "Pick a folder and tick the patients to add. You can also drop patient folders "
                                 "onto the window.", "Ctrl+O")
        self.results_action = action("results", "Results Folder…", self.choose_results_root,
                                     "Choose where results are saved. Its finished series are listed under Results.")
        toolbar.addSeparator()
        self.run_action = action("run", "Run", self.run, "Process every series under “To process”.", "F5")
        toolbar.widgetForAction(self.run_action).setObjectName("primary")
        self.cancel_action = action("cancel", "Cancel", self.cancel,
                                    "Stop processing now. The series in progress is discarded.")
        toolbar.addSeparator()
        self.clear_action = action("clear", "Clear from List", self.clear_selected,
                                   "Hide the selected series from the list to keep it tidy. "
                                   "Their files stay in the results folder.", "Del")
        self.clear_action.setShortcut(QKeySequence())  # the lists handle the Delete key themselves
        toolbar.addSeparator()
        self.explorer_action = action("explorer", "Show Results Folder", self.open_results_root,
                                      "Open the results folder in File Explorer.")

    def _build_body(self):
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search patients…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)

        self.queue_tree = CaseTree(self.clear_selected)
        self.results_tree = CaseTree(self.clear_selected)
        self.queue_count = QLabel()
        self.queue_count.setObjectName("countPill")
        self.results_count = QLabel()
        self.results_count.setObjectName("countPill")
        self.show_cleared = QCheckBox()
        self.show_cleared.setObjectName("muted")
        self.show_cleared.setToolTip("Show the series you cleared from the list (in grey). "
                                     "Right-click one to put it back.")
        self.show_cleared.toggled.connect(self._on_show_cleared)
        for tree in (self.queue_tree, self.results_tree):
            tree.itemSelectionChanged.connect(lambda t=tree: self._on_selection(t))
            tree.itemClicked.connect(lambda *_: self._leave_home())
            tree.customContextMenuRequested.connect(lambda pos, t=tree: self._context_menu(t, pos))

        remove = QToolButton()
        remove.setObjectName("flat")
        remove.setIcon(icon("remove"))
        remove.setText("Remove")
        remove.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        remove.setToolTip("Remove the selected series from this list (no files are touched).")
        remove.clicked.connect(self.remove_from_queue)

        def section(title, count, tree, extra=None):
            box = QWidget()
            layout = QVBoxLayout(box)
            layout.setContentsMargins(0, 8, 0, 0)
            layout.setSpacing(6)
            header = QHBoxLayout()
            label = QLabel(title)
            label.setObjectName("sectionTitle")
            header.addWidget(label)
            header.addWidget(count)
            header.addStretch(1)
            if extra:
                header.addWidget(extra)
            layout.addLayout(header)
            layout.addWidget(tree, 1)
            return box

        lists = QSplitter(Qt.Vertical)
        lists.addWidget(section("To process", self.queue_count, self.queue_tree, remove))
        lists.addWidget(section("Results", self.results_count, self.results_tree, self.show_cleared))
        lists.setSizes([250, 550])
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(10, 10, 4, 8)
        left_layout.addWidget(self.search)
        left_layout.addWidget(lists, 1)

        self.slices = SliceViewer()
        self.mesh = MeshViewer()
        self.class_bar = ClassBar()
        self.summary = TablePanel(SUMMARY_FILE, "summary.csv")
        volumes = QWidget()
        volumes_layout = QVBoxLayout(volumes)
        volumes_layout.addWidget(self.class_bar)
        volumes_layout.addWidget(self.summary, 1)
        self.radiomics = TablePanel(RADIOMICS_FILE, "radiomics.csv")
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self.slices, icon("slices"), "Slices")
        self.tabs.addTab(self.mesh, icon("cube"), "3D")
        self.tabs.addTab(volumes, icon("chart"), "Volumes")
        self.tabs.addTab(self.radiomics, icon("table"), "Radiomics")
        self.tabs.currentChanged.connect(lambda *_: self._maybe_build_meshes())

        self.welcome = WelcomePage(self.add_patients, self.choose_results_root)
        self.right = QStackedWidget()
        self.right.addWidget(self.welcome)
        self.right.addWidget(self.tabs)

        self.splitter = CollapsibleSplitter(default_left=480)
        self.splitter.addWidget(left)
        self.splitter.addWidget(self.right)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setHandleWidth(8)
        self.setCentralWidget(self.splitter)
        self._layout_done = False

    def _build_status_bar(self):
        self.status = QLabel()
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(260)
        self.progress.setVisible(False)
        self.results_label = QLabel()
        self.results_label.setStyleSheet("color: #666;")
        self.statusBar().addWidget(self.status, 1)
        self.statusBar().addPermanentWidget(self.results_label)
        self.statusBar().addPermanentWidget(self.progress)
        self._update_results_label()

    # --- adding patients -----------------------------------------------------

    def add_patients(self):
        start = self.prefs.value("patients_dir", "")
        dialog = AddPatientsDialog(self, Path(start) if start else None,
                                   {c.patient_id for c in self.cases.values() if not c.cleared})
        if dialog.exec() and dialog.chosen:
            self.prefs.setValue("patients_dir", str(dialog.chosen[0].parent))
            self._discover(dialog.chosen)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(Path(u.toLocalFile()).is_dir() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        folders = [Path(u.toLocalFile()) for u in event.mimeData().urls() if Path(u.toLocalFile()).is_dir()]
        if folders:
            self._discover(folders)

    def _discover(self, patient_dirs: list[Path]):
        if self.discover_worker and self.discover_worker.isRunning():
            QMessageBox.information(self, "Busy", "Still reading the previous folders. Please wait.")
            return
        self.discover_worker = DiscoverWorker(patient_dirs)
        self.discover_worker.progress.connect(self.status.setText)
        self.discover_worker.found.connect(self._on_discovered)
        QApplication.setOverrideCursor(Qt.BusyCursor)
        self.discover_worker.start()
        self._update_actions()

    def _on_discovered(self, records: list[SeriesRecord]):
        QApplication.restoreOverrideCursor()
        plausible = [r for r in records if is_plausible_ct(r, self.settings)]
        skipped = len(records) - len(plausible)
        assign_output_dirs(plausible)
        added = finished = rerun = 0
        for record in plausible:
            key = (record.patient_id, record.uid)
            case = self.cases.get(key)
            if case is not None:
                if case.record is None and case.metadata.get("output_dir"):
                    record.output_parts = case.metadata["output_dir"].split("/")  # keep its results folder
                case.record = record
                if case.cleared:  # added again: show it again
                    case.cleared = False
                    self._save_cleared()
                if key in self.rerun_keys:
                    self.rerun_keys.discard(key)
                    case.status, case.error = "Waiting", ""
                    rerun += 1
                self._place(case)
                continue
            if self.results_root is not None:
                avoid_conflict(self.results_root, record)
            case = Case(record.patient_id, record.uid, record.metadata(), record=record)
            self.cases[key] = case
            if self._attach_existing_results(case):
                finished += 1
            else:
                added += 1
            self._place(case)
        parts = []
        if added:
            parts.append(f"Added {added} series to “To process”. Press Run when ready.")
        if finished:
            parts.append(f"{finished} series already had results (listed under Results).")
        if rerun:
            parts.append(f"{rerun} series will be processed again. Press Run.")
        if not parts:
            parts.append("No new CT series found.")
        if skipped:
            parts.append(f"Skipped {skipped} scout, dose report or very short series.")
        self.status.setText(" ".join(parts))
        self._refresh_all()

    def _attach_existing_results(self, case: Case) -> bool:
        """Mark a series done when its results are already in the results folder."""
        if case.status == "Running" or self.results_root is None or case.record is None:
            return False
        folder = series_dir(self.results_root, case.record)
        if is_complete(folder):
            try:
                if read_metadata(folder).get("series_uid") != case.uid:
                    return False
            except (OSError, ValueError):
                return False
            self._mark_done(case, folder)
            return True
        return False

    def _mark_done(self, case: Case, folder: Path):
        case.folder, case.status, case.error, case.percent = folder, "Done", "", 100
        case.warnings = read_qc_warnings(folder)
        total = read_timings(folder).get("total")
        case.minutes = round(total / 60, 1) if total else None
        case.metadata = read_metadata(folder) if (folder / "details").is_dir() else case.metadata

    # --- results folder ------------------------------------------------------

    def choose_results_root(self) -> bool:
        folder = QFileDialog.getExistingDirectory(
            self, "Choose where to save results", str(self.results_root or self._last_dir()))
        if not folder:
            return False
        self.set_results_root(Path(folder))
        return True

    def set_results_root(self, folder: Path, quiet: bool = False):
        if self.run_worker and self.run_worker.isRunning():
            QMessageBox.information(self, "Busy", "Change the results folder after processing has finished.")
            return
        self.results_root = folder
        self.prefs.setValue("results_root", str(folder))
        self._update_results_label()
        self.views.clear()

        # Results listed from the old folder belong to that folder.
        for case in list(self.cases.values()):
            if case.status == "Done":
                if case.record is None:
                    self._remove_case(case)
                else:
                    case.status, case.folder, case.warnings = "Waiting", None, []

        QApplication.setOverrideCursor(Qt.BusyCursor)
        try:
            found = 0
            for result_folder in scan_results(folder):
                try:
                    metadata = read_metadata(result_folder)
                except (OSError, ValueError):
                    continue
                key = (str(metadata.get("patient_id")), str(metadata.get("series_uid")))
                case = self.cases.get(key)
                if case is None:
                    case = Case(key[0], key[1], metadata)
                    self.cases[key] = case
                self._mark_done(case, result_folder)
                found += 1
            for case in self.cases.values():
                if case.status != "Done":
                    self._attach_existing_results(case)
            cleared = self._load_cleared()
            for case in self.cases.values():
                case.cleared = case.finished and case.uid in cleared
        finally:
            QApplication.restoreOverrideCursor()
        for case in self.cases.values():
            self._place(case)
        if not quiet:
            self.status.setText(f"Results folder: {folder}. {found} finished series found there.")
        self._refresh_all()

    def open_results_root(self):
        if self.results_root:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.results_root)))

    def _update_results_label(self):
        self.results_label.setText(f"Results: {self.results_root}" if self.results_root else "Results: not chosen")

    # --- the two lists -------------------------------------------------------

    def _tree_for(self, case: Case) -> CaseTree | None:
        if not case.finished:
            return self.queue_tree
        if case.cleared and not self.show_cleared.isChecked():
            return None  # cleared from the list (files untouched)
        return self.results_tree

    def _place(self, case: Case):
        """Put the case's row in the right list (moving it if needed) and update it."""
        tree = self._tree_for(case)
        item = self.items.get(case.key)
        if tree is None:
            if item is not None:
                self.items.pop(case.key)
                if item.parent() is not None:
                    self._take_item(item)
            return
        if item is not None and item.treeWidget() is not tree:
            selected = item.isSelected()
            self._take_item(item)
            item = None
        else:
            selected = False
        if item is None:
            parent = self._patient_item(tree, case.patient_id)
            item = QTreeWidgetItem([case.folder_label, str(case.metadata.get("slice_count", "")), ""])
            item.setData(0, Qt.UserRole, list(case.key))
            parent.addChild(item)
            parent.sortChildren(0, Qt.AscendingOrder)
            parent.setExpanded(True)
            self.items[case.key] = item
            if selected:
                tree.setCurrentItem(item)
        self._update_row(case)

    def _patient_item(self, tree: CaseTree, patient_id: str) -> QTreeWidgetItem:
        for i in range(tree.topLevelItemCount()):
            if tree.topLevelItem(i).text(0) == patient_id:
                return tree.topLevelItem(i)
        parent = QTreeWidgetItem([patient_id, "", ""])
        font = parent.font(0)
        font.setBold(True)
        parent.setFont(0, font)
        tree.addTopLevelItem(parent)
        tree.sortItems(0, Qt.AscendingOrder)
        return parent

    def _take_item(self, item: QTreeWidgetItem):
        parent = item.parent()
        tree = item.treeWidget()
        parent.removeChild(item)
        if parent.childCount() == 0:
            tree.takeTopLevelItem(tree.indexOfTopLevelItem(parent))

    def _remove_case(self, case: Case):
        self.cases.pop(case.key, None)
        self.views.pop(case.key, None)
        item = self.items.pop(case.key, None)
        if item is not None and item.parent() is not None:
            self._take_item(item)

    def _update_row(self, case: Case):
        item = self.items.get(case.key)
        if item is None:
            return
        shown = "Cleared" if case.cleared else case.shown_status
        item.setText(0, case.folder_label)
        item.setText(2, f"{case.percent}%" if shown == "Running" else shown)
        item.setData(2, STATUS_ROLE, shown)
        font = item.font(0)
        font.setItalic(case.cleared)
        item.setFont(0, font)
        item.setForeground(0, QBrush(QColor("#9aa4ad" if case.cleared else "#1f2933")))
        source = "\n".join(case.metadata.get("source_directories", [])) or str(case.folder or "")
        slices = case.metadata.get("slice_count", "?")
        item.setToolTip(0, f"{case.patient_id} › {case.folder_path}\n{case.details} · {slices} slices\n{source}")
        if case.status == "Failed":
            item.setToolTip(2, case.error.strip()[-1500:])
        elif case.warnings:
            item.setToolTip(2, "Please check the lung mask:\n" + qc_text(case.warnings))
        elif case.minutes:
            item.setToolTip(2, f"Processed in {case.minutes} min")
        else:
            item.setToolTip(2, "")

    def _refresh_all(self):
        queue_n = sum(not c.finished for c in self.cases.values())
        results_n = sum(c.finished and not c.cleared for c in self.cases.values())
        cleared_n = sum(c.finished and c.cleared for c in self.cases.values())
        self.queue_count.setText(str(queue_n))
        self.results_count.setText(str(results_n))
        self.show_cleared.setText(f"Show cleared ({cleared_n})")
        self.show_cleared.setVisible(cleared_n > 0 or self.show_cleared.isChecked())
        self.right.setCurrentIndex(0 if not self.cases or self.home_shown else 1)
        self._apply_filter()
        self._update_actions()
        self.show_selected()

    def _apply_filter(self):
        query = self.search.text().strip().lower()
        for tree in (self.queue_tree, self.results_tree):
            for i in range(tree.topLevelItemCount()):
                parent = tree.topLevelItem(i)
                patient_match = query in parent.text(0).lower()
                any_child = False
                for j in range(parent.childCount()):
                    child = parent.child(j)
                    visible = not query or patient_match or query in child.text(0).lower() \
                        or query in child.toolTip(0).lower()
                    child.setHidden(not visible)
                    any_child |= visible
                parent.setHidden(bool(query) and not any_child)

    def go_home(self):
        """Show the start screen; clicking a series (or Run) goes back to the viewer."""
        self.home_shown = True
        self.right.setCurrentIndex(0)

    def _leave_home(self):
        if self.home_shown:
            self.home_shown = False
            self.right.setCurrentIndex(0 if not self.cases else 1)

    def _on_selection(self, tree: CaseTree):
        if tree.selectedItems():
            self._leave_home()
        if tree.selectedItems():
            other = self.results_tree if tree is self.queue_tree else self.queue_tree
            other.blockSignals(True)
            other.clearSelection()
            other.blockSignals(False)
        self.show_selected()

    def _selected_cases(self, tree: CaseTree) -> list[Case]:
        """Selected series; a selected patient row selects all its series."""
        keys = []
        for item in tree.selectedItems():
            children = [item.child(j) for j in range(item.childCount())] if item.parent() is None else [item]
            for child in children:
                key = tuple(child.data(0, Qt.UserRole))
                if key not in keys:
                    keys.append(key)
        return [self.cases[k] for k in keys if k in self.cases]

    def selected_case(self) -> Case | None:
        for tree in (self.results_tree, self.queue_tree):
            item = tree.currentItem()
            if item is not None and item.isSelected() and item.parent() is not None:
                return self.cases.get(tuple(item.data(0, Qt.UserRole)))
        return None

    def _context_menu(self, tree: CaseTree, pos):
        item = tree.itemAt(pos)
        if item is None:
            return
        if not item.isSelected():
            tree.clearSelection()
            item.setSelected(True)
        cases = self._selected_cases(tree)
        menu = QMenu(self)
        if tree is self.results_tree:
            if len(cases) == 1:
                menu.addAction(icon("explorer"), "Show in File Explorer",
                               lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(cases[0].folder))))
            menu.addAction(icon("rerun"), f"Process again ({len(cases)} series)", lambda: self.rerun(cases))
            menu.addSeparator()
            cleared = [c for c in cases if c.cleared]
            if cleared:
                menu.addAction(icon("restore"), f"Put back in the list ({len(cleared)} series)",
                               lambda: self.restore_to_list(cleared))
            shown = [c for c in cases if not c.cleared]
            if shown:
                menu.addAction(icon("clear"), f"Clear from list ({len(shown)} series)", self.clear_selected)
            menu.addSeparator()
            menu.addAction(icon("delete"), f"Delete files… ({len(cases)} series)", lambda: self.delete_files(cases))
        else:
            if len(cases) == 1 and cases[0].metadata.get("source_directories"):
                source = cases[0].metadata["source_directories"][0]
                menu.addAction(icon("explorer"), "Show DICOM folder",
                               lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(source)))
            menu.addAction(icon("remove"), f"Remove from list ({len(cases)} series)", self.remove_from_queue)
        menu.exec(tree.viewport().mapToGlobal(pos))

    # --- viewing ---------------------------------------------------------------

    def show_selected(self):
        case = self.selected_case()
        if case and case.finished:
            if case.key in self.views:
                self.views.move_to_end(case.key)
                self._show_view(case.key)
            else:
                self._show_message("Loading…")
                self._start_background(LoadWorker(case.key, case.folder), "loaded", self._on_loaded)
        else:
            if case is None:
                text = "Select a series to review it."
            elif case.status == "Failed":
                last = case.error.strip().splitlines()[-1] if case.error.strip() else ""
                text = f"Processing failed:\n\n{last}\n\nHover over “Failed” for details, or right-click to remove."
            elif case.status == "Running":
                text = f"Processing… {case.percent}%"
            else:
                text = "Not processed yet.\n\nPress Run to process everything under “To process”."
            self._show_message(text)

        entries = [(c.label, c.folder) for c in self.cases.values() if c.finished]
        selected = case.label if case else None
        self.summary.refresh(entries, selected)
        self.radiomics.refresh(entries, selected)
        if case and case.finished:
            try:
                self.class_bar.set_rows(f"{case.label}   ({case.details})", read_csv(case.folder / SUMMARY_FILE)[1])
            except OSError:
                self.class_bar.clear()
        else:
            self.class_bar.clear()

    def _start_background(self, worker, signal_name, slot):
        getattr(worker, signal_name).connect(slot)
        worker.finished.connect(lambda w=worker: self.background.remove(w) if w in self.background else None)
        self.background.append(worker)
        worker.start()

    def _show_message(self, text: str):
        self.slices.show_message(text)
        self.mesh.show_message(text)

    def _show_view(self, key):
        view = self.views[key]
        case = self.cases.get(key)
        if case:
            self.slices.set_caption(f"<b>{case.patient_id}</b>  ·  {case.folder_path}<br>{case.details}")
        self.slices.set_case(view)
        self.mesh.set_case(view)
        self._maybe_build_meshes()

    def _on_loaded(self, key, view, error):
        if view is None:
            if self.selected_case() and self.selected_case().key == key:
                self._show_message(f"Could not open the results:\n\n{error.strip().splitlines()[-1]}")
            return
        self.views[key] = view
        while len(self.views) > VIEW_CACHE_SIZE:
            self.views.popitem(last=False)
        case = self.selected_case()
        if case and case.key == key:
            self._show_view(key)

    def _maybe_build_meshes(self):
        """Build the 3D surfaces only when the 3D tab is open (it is the slowest view)."""
        case = self.selected_case()
        if self.tabs.currentWidget() is not self.mesh or not case or case.key not in self.views:
            return
        view = self.views[case.key]
        if view.meshes is None and not getattr(view, "building", False):
            view.building = True
            self._start_background(MeshWorker(case.key, view), "built", self._on_meshes)

    def _on_meshes(self, key, meshes, error):
        view = self.views.get(key)
        if view is None:
            return
        view.building = False
        if meshes is None:
            self.mesh.show_message(f"Could not build the 3D view:\n\n{error.strip().splitlines()[-1]}")
            return
        view.meshes = meshes
        case = self.selected_case()
        if case and case.key == key:
            self.mesh.set_case(view)

    # --- processing ---------------------------------------------------------

    def run(self):
        if self.results_root is None:
            QMessageBox.information(self, "Choose a results folder",
                                    "First choose the folder where the results will be saved.")
            if not self.choose_results_root():
                return
        jobs = []
        for case in list(self.cases.values()):
            if case.finished or case.record is None or case.status not in ("Waiting", "Failed"):
                continue
            if case.key not in self.rerun_keys and self._attach_existing_results(case):
                self._place(case)
                continue
            jobs.append((case.key, case.record, series_dir(self.results_root, case.record)))
        if not jobs:
            self.status.setText("Nothing to run: “To process” is empty.")
            self._refresh_all()
            return
        self._leave_home()
        self.batch_keys, self.batch_done = [job[0] for job in jobs], 0
        self.durations, self.series_started_at = [], {}
        self.cancelled = False
        self.run_worker = RunWorker(jobs, self.settings, self.results_root)
        self.run_worker.series_started.connect(self._on_started)
        self.run_worker.progress.connect(self._on_progress)
        self.run_worker.series_finished.connect(self._on_finished)
        self.run_worker.finished.connect(self._on_all_finished)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.run_worker.start()
        self._update_actions()

    def cancel(self):
        if self.run_worker and self.run_worker.isRunning():
            self.cancelled = True
            self.run_worker.cancel()
            self.cancel_action.setEnabled(False)
            self.status.setText("Cancelling…")

    def _on_started(self, key):
        case = self.cases[key]
        case.status, case.error, case.percent = "Running", "", 0
        self.series_started_at[key] = time.monotonic()
        self._place(case)
        if self.selected_case() is case:
            self.show_selected()

    def _time_left(self, key, percent) -> str:
        remaining_after = len(self.batch_keys) - self.batch_done - 1
        elapsed = time.monotonic() - self.series_started_at.get(key, time.monotonic())
        if self.durations:
            average = sum(self.durations) / len(self.durations)
            seconds = max(average - elapsed, 0) + remaining_after * average
        elif percent >= 15:
            per_series = elapsed * 100 / percent
            seconds = per_series - elapsed + remaining_after * per_series
        else:
            return "estimating time…"
        minutes = round(seconds / 60)
        return "less than a minute left" if minutes < 1 else f"about {minutes} min left"

    def _on_progress(self, key, percent, message):
        case = self.cases[key]
        case.percent = percent
        self._update_row(case)
        total = len(self.batch_keys)
        self.progress.setValue(int((self.batch_done * 100 + percent) / max(1, total)))
        prefix = f"Series {self.batch_done + 1} of {total} · " if total > 1 else ""
        self.status.setText(f"{prefix}{case.label}: {message} · {self._time_left(key, percent)}")

    def _on_finished(self, key, outcome, payload):
        case = self.cases[key]
        self.rerun_keys.discard(key)
        if outcome == "done":
            folder, _timings = payload
            self._mark_done(case, Path(folder))
            self.views.pop(key, None)
        elif outcome == "failed":
            case.status, case.error = "Failed", payload
        else:  # cancelled
            case.status, case.percent = "Waiting", 0
        if outcome != "cancelled":
            self.batch_done += 1
            started = self.series_started_at.get(key)
            if outcome == "done" and started:
                self.durations.append(time.monotonic() - started)
        self.progress.setValue(int(self.batch_done * 100 / max(1, len(self.batch_keys))))
        self._place(case)
        self._write_tables()
        self._refresh_all()

    def _on_all_finished(self):
        self.progress.setVisible(False)
        done = sum(c.finished for c in self.cases.values())
        failed = sum(c.status == "Failed" for c in self.cases.values())
        check = sum(c.finished and bool(c.warnings) for c in self.cases.values())
        text = ("Cancelled. " if self.cancelled else "Finished. ") + f"{done} series have results"
        if check:
            text += f", {check} need checking (hover “Check”)"
        if failed:
            text += f", {failed} failed (hover “Failed” for details)"
        self.status.setText(text + ".")
        self._update_actions()

    def rerun(self, cases: list[Case]):
        """Process finished series again. Their old results go to the Recycle Bin when the new ones are ready."""
        if self.run_worker and self.run_worker.isRunning():
            QMessageBox.information(self, "Busy", "Wait until the current processing has finished.")
            return
        answer = QMessageBox.question(
            self, "Process again",
            f"Process {len(cases)} series again?\n\nWhen the new results are ready they replace the current ones; "
            "the current results are moved to the Recycle Bin, not deleted.")
        if answer != QMessageBox.Yes:
            return
        need_dicom = []
        for case in cases:
            self.rerun_keys.add(case.key)
            if case.record is not None:
                case.status, case.folder, case.error = "Waiting", None, ""
                self.views.pop(case.key, None)
                self._place(case)
            else:
                source = case.metadata.get("source_folder")
                if source and Path(source).is_dir():
                    need_dicom.append(case)
                else:
                    self.rerun_keys.discard(case.key)
                    QMessageBox.warning(self, "DICOM not found",
                                        f"The DICOM folder of {case.label} is no longer at\n{source}\n\n"
                                        "Add the patient again with “Add Patients…” to process it again.")
        if need_dicom:
            # Results-only series: find their DICOM again; _on_discovered moves them to "To process".
            for case in need_dicom:
                case.status, case.folder = "Waiting", None
                self.views.pop(case.key, None)
                self._place(case)
            self._discover(sorted({Path(c.metadata["source_folder"]) for c in need_dicom}))
        self._refresh_all()

    # --- removing and deleting -------------------------------------------------

    def remove_from_queue(self):
        cases = [c for c in self._selected_cases(self.queue_tree) if c.status != "Running"]
        for case in cases:
            self.rerun_keys.discard(case.key)
            self._remove_case(case)
        if cases:
            self.status.setText(f"Removed {len(cases)} series from “To process”. No files were changed.")
        self._refresh_all()

    def clear_selected(self):
        """Hide the selected series from the lists. No files are changed."""
        if self.queue_tree.selectedItems() and not self.results_tree.selectedItems():
            self.remove_from_queue()
            return
        cases = [c for c in self._selected_cases(self.results_tree) if c.finished and not c.cleared]
        if not cases:
            self.status.setText("Select series (or a patient) under Results first, then Clear from List.")
            return
        for case in cases:
            case.cleared = True
            self.views.pop(case.key, None)
            self._place(case)
        self._save_cleared()
        self._refresh_all()
        self.status.setText(f"Cleared {len(cases)} series from the list. Their files are still in the results "
                            "folder; tick “Show cleared” to see them again.")

    def delete_files(self, cases: list[Case]):
        """Move the selected series' result files to the Recycle Bin (never deleted permanently)."""
        cases = [c for c in cases if c.finished and c.folder is not None]
        if not cases:
            return
        if self.run_worker and self.run_worker.isRunning():
            QMessageBox.information(self, "Busy", "Delete files after processing has finished.")
            return
        files = [f for c in cases for f in c.folder.rglob("*") if f.is_file()]
        size_mb = sum(f.stat().st_size for f in files) / 2**20
        names = "\n".join(f"   • {c.label}" for c in cases[:12])
        if len(cases) > 12:
            names += f"\n   … and {len(cases) - 12} more"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Delete files")
        box.setText(f"Move the result files of {len(cases)} series to the Recycle Bin?")
        box.setInformativeText(
            f"{names}\n\n{len(files)} files, {size_mb:.0f} MB, from the results folder.\n"
            "The DICOM files are not touched. You can restore the results from the Recycle Bin.")
        delete = box.addButton("Move to Recycle Bin", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is not delete:
            return

        deleted, failed, no_bin = 0, [], False
        for case in cases:
            folder = case.folder
            self.views.pop(case.key, None)
            result = QFile.moveToTrash(str(folder))
            if (result[0] if isinstance(result, tuple) else bool(result)) or not folder.exists():
                remove_empty_parents(folder, self.results_root)
                self._remove_case(case)
                deleted += 1
            else:
                failed.append(case.label)
                no_bin = True
        self._save_cleared()
        self._write_tables()
        self._refresh_all()
        text = f"Moved {deleted} series to the Recycle Bin."
        if failed:
            text += f" {len(failed)} could not be moved."
        self.status.setText(text)
        if no_bin:
            QMessageBox.information(
                self, "Not deleted",
                f"{len(failed)} series could not be moved to the Recycle Bin. This drive may have no Recycle Bin "
                "(for example, a network or USB drive), or the files are open in another program.\n\n"
                "Nothing was deleted permanently. Delete them in File Explorer if you are sure.")

    def restore_to_list(self, cases: list[Case]):
        for case in cases:
            case.cleared = False
            self._place(case)
        self._save_cleared()
        self._refresh_all()
        self.status.setText(f"Put {len(cases)} series back in the list.")

    def _on_show_cleared(self, _checked):
        for case in self.cases.values():
            if case.cleared:
                self._place(case)
        self._refresh_all()

    def _load_cleared(self) -> set[str]:
        """Series UIDs cleared from the list, remembered in the results folder."""
        try:
            data = json.loads((self.results_root / CLEARED_FILE).read_text(encoding="utf-8"))
            return set(data.get("cleared_series_uids", []))
        except (OSError, ValueError, TypeError, AttributeError):
            return set()

    def _save_cleared(self):
        if self.results_root is None:
            return
        uids = sorted(c.uid for c in self.cases.values() if c.cleared)
        data = {"note": "Series hidden from the app's Results list. Their files are untouched. "
                        "Delete this file to show them all again.",
                "cleared_series_uids": uids}
        try:
            (self.results_root / CLEARED_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            self.status.setText("Could not save the cleared list (is the results folder read-only?).")

    def _write_tables(self):
        """Update all_summary.csv, all_radiomics.csv and series_manifest.csv in the results folder."""
        if self.results_root is None:
            return
        rows = []
        for case in sorted(self.cases.values(), key=lambda c: c.label):
            m = case.metadata
            rows.append({
                "Patient ID": case.patient_id, "Results Folder": case.output_dir, "Series UID": case.uid,
                "Acquisition Date": m.get("acquisition_date", ""), "Series Description": m.get("series_description", ""),
                "Protocol": m.get("protocol", ""), "Series Number": m.get("series_number", ""),
                "Kernel": m.get("kernel", ""), "Slices": m.get("slice_count", ""),
                "Status": {"Done": "SUCCESS", "Failed": "FAILED"}.get(case.status, case.status.upper()),
                "QC Warnings": ";".join(case.warnings), "Minutes": case.minutes or "",
                "Error": case.error.strip().splitlines()[-1] if case.error.strip() else "",
            })
        try:
            write_manifest(self.results_root, rows)
            write_combined_tables(self.results_root, [c.folder for c in self.cases.values() if c.finished])
        except PermissionError:
            self.status.setText("Could not update all_summary.csv / all_radiomics.csv: close them in Excel, "
                                "and they will update after the next series.")
        except OSError:
            self.status.setText(f"Could not update the combined tables: {traceback.format_exc().splitlines()[-1]}")

    # --- helpers -------------------------------------------------------------

    def _update_actions(self):
        running = bool(self.run_worker and self.run_worker.isRunning())
        reading = bool(self.discover_worker and self.discover_worker.isRunning())
        waiting = any(not c.finished and c.record is not None and c.status in ("Waiting", "Failed")
                      for c in self.cases.values())
        self.run_action.setEnabled(not running and not reading and waiting)
        self.cancel_action.setEnabled(running)
        self.add_action.setEnabled(not reading)
        self.results_action.setEnabled(not running)
        self.clear_action.setEnabled(not running)
        self.cancel_action.setVisible(running)
        self.explorer_action.setEnabled(self.results_root is not None)

    def _last_dir(self) -> str:
        return str(self.prefs.value("last_dir", str(Path.home())))

    def showEvent(self, event):
        super().showEvent(event)
        if not self._layout_done:  # the default layout; adjustments are not remembered between launches
            self._layout_done = True
            left = max(420, min(560, int(self.width() * 0.3)))
            self.splitter.default_left = left
            self.splitter.setSizes([left, max(400, self.width() - left)])

    def closeEvent(self, event):
        if self.run_worker and self.run_worker.isRunning():
            answer = QMessageBox.question(
                self, "Still processing",
                "A series is still being processed. Quit anyway?\n\nThe series in progress will be discarded; "
                "finished series are kept.")
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.run_worker.cancel()
            self.run_worker.wait(15000)
        if self.discover_worker and self.discover_worker.isRunning():
            self.discover_worker.stop()
            self.discover_worker.wait(5000)
        for worker in list(self.background):
            worker.wait(15000)
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName("SegApp")
    app.setWindowIcon(app_icon())
    apply_theme(app)
    window = MainWindow()
    window.resize(1500, 900)
    window.show()
    sys.exit(app.exec())
