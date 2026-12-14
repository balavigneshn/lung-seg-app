"""The Add Patients window: pick a folder, tick any number of patient folders in it."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout,
)

from .icons import icon


def looks_like_patient(folder: Path) -> bool:
    """True when DICOM data sits directly in this folder (a DICOMDIR file or .dcm files)."""
    try:
        for entry in folder.iterdir():
            if entry.is_file() and (entry.name.upper() == "DICOMDIR" or entry.suffix.lower() == ".dcm"):
                return True
    except OSError:
        pass
    return False


class PatientList(QListWidget):
    """Clicking the checkbox of a highlighted row ticks every highlighted row
    (a plain list would first drop the other highlighted rows)."""

    def __init__(self, toggle_selected):
        super().__init__()
        self.toggle_selected = toggle_selected

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item is not None and item.isSelected() and len(self.selectedItems()) > 1 \
                and event.position().x() < self.visualItemRect(item).left() + 26:
            self.toggle_selected(item)
            event.accept()
            return
        super().mousePressEvent(event)


class AddPatientsDialog(QDialog):
    """Lists the patient folders inside a folder, with checkboxes.

    Tick several at once: select rows with Ctrl-click or Shift-click, then tick
    any one of them (or press Space). If a single patient's folder is chosen,
    the patients next to it are listed too, with that one ticked.
    """

    def __init__(self, parent, start_folder: Path | None, already_added: set[str]):
        super().__init__(parent)
        self.setWindowTitle("Add patients")
        self.setWindowIcon(icon("add_patients"))
        self.resize(620, 620)
        self.already_added = already_added
        self.chosen: list[Path] = []
        self._updating = False

        self.path = QLineEdit()
        self.path.setPlaceholderText("Folder that holds the patient folders")
        self.path.returnPressed.connect(lambda: self.show_folder(Path(self.path.text().strip())))
        browse = QPushButton(icon("results"), "  Browse…")
        browse.clicked.connect(self.browse)
        top = QHBoxLayout()
        top.addWidget(self.path, 1)
        top.addWidget(browse)

        self.hint = QLabel()
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)

        self.list = PatientList(self._toggle_highlighted_from)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setAlternatingRowColors(True)
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.itemDoubleClicked.connect(self._toggle)

        select_all = QPushButton("Select all")
        select_all.clicked.connect(lambda: self._set_all(Qt.Checked))
        select_none = QPushButton("Select none")
        select_none.clicked.connect(lambda: self._set_all(Qt.Unchecked))
        tick_selected = QPushButton("Tick highlighted")
        tick_selected.setToolTip("Tick every highlighted row (highlight with Ctrl-click or Shift-click).")
        tick_selected.clicked.connect(self._tick_highlighted)
        self.count = QLabel()
        self.count.setObjectName("muted")
        row = QHBoxLayout()
        row.addWidget(select_all)
        row.addWidget(select_none)
        row.addWidget(tick_selected)
        row.addStretch(1)
        row.addWidget(self.count)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setObjectName("primary")
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.hint)
        layout.addWidget(self.list, 1)
        layout.addLayout(row)
        layout.addWidget(self.buttons)

        if start_folder and start_folder.is_dir():
            self.show_folder(start_folder)
        else:
            self._update_count()
            self.hint.setText("Click Browse… and choose the folder that holds your patient folders.")

    def browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose the folder that holds the patient folders",
                                                  self.path.text() or str(Path.home()))
        if folder:
            self.show_folder(Path(folder))

    def show_folder(self, folder: Path, ticked: Path | None = None):
        if not folder.is_dir():
            self.hint.setText(f"Folder not found: {folder}")
            return
        if looks_like_patient(folder) and ticked is None:
            # A single patient's folder: show the patients next to it, with this one ticked.
            self.show_folder(folder.parent, ticked=folder)
            return
        self.folder = folder
        self.path.setText(str(folder))
        subfolders = sorted((p for p in folder.iterdir() if p.is_dir()), key=lambda p: p.name.lower())
        self._updating = True
        self.list.clear()
        for sub in subfolders:
            item = QListWidgetItem(sub.name)
            item.setData(Qt.UserRole, str(sub))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            if sub.name in self.already_added:
                item.setText(f"{sub.name}    · already in the app")
                item.setForeground(Qt.gray)
            if ticked is not None:
                item.setCheckState(Qt.Checked if sub == ticked else Qt.Unchecked)
            else:
                item.setCheckState(Qt.Unchecked if sub.name in self.already_added else Qt.Checked)
            self.list.addItem(item)
        self._updating = False
        if not subfolders:
            self.hint.setText("This folder has no subfolders. Add it as one patient with “Add this folder”.")
        else:
            self.hint.setText("Tick the patients to add. To tick several at once, highlight them with "
                              "Ctrl-click or Shift-click, then tick one of them (or press Space).")
        self._update_count()

    def _set_all(self, state):
        self._updating = True
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)
        self._updating = False
        self._update_count()

    def _tick_highlighted(self):
        self._updating = True
        for item in self.list.selectedItems():
            item.setCheckState(Qt.Checked)
        self._updating = False
        self._update_count()

    def _toggle_highlighted_from(self, item):
        state = Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked
        self._updating = True
        for other in self.list.selectedItems():
            other.setCheckState(state)
        self._updating = False
        self._update_count()

    def _toggle(self, item):
        item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)

    def _on_item_changed(self, item):
        if self._updating:
            return
        # Ticking one highlighted row ticks all highlighted rows.
        if item.isSelected() and len(self.list.selectedItems()) > 1:
            self._updating = True
            for other in self.list.selectedItems():
                other.setCheckState(item.checkState())
            self._updating = False
        self._update_count()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Space and self.list.hasFocus() and self.list.selectedItems():
            items = self.list.selectedItems()
            state = Qt.Unchecked if all(i.checkState() == Qt.Checked for i in items) else Qt.Checked
            self._updating = True
            for item in items:
                item.setCheckState(state)
            self._updating = False
            self._update_count()
            return
        super().keyPressEvent(event)

    def _ticked(self) -> list[Path]:
        return [Path(self.list.item(i).data(Qt.UserRole)) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.Checked]

    def _update_count(self):
        n = len(self._ticked())
        self.count.setText(f"{n} of {self.list.count()} ticked")
        ok = self.buttons.button(QDialogButtonBox.Ok)
        if self.list.count() == 0 and getattr(self, "folder", None):
            ok.setText("Add this folder")
            ok.setEnabled(True)
        else:
            ok.setText(f"Add {n} patient{'s' if n != 1 else ''}")
            ok.setEnabled(n > 0)

    def _accept(self):
        if self.list.count() == 0 and getattr(self, "folder", None):
            self.chosen = [self.folder]
        else:
            self.chosen = self._ticked()
        self.accept()
