"""Result tables (summary and radiomics) for all finished series."""

import csv
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .loading import read_csv


class NumericItem(QTableWidgetItem):
    """Sorts numbers by value, not alphabetically."""

    def __init__(self, text: str):
        super().__init__(text)
        try:
            self.number = float(text)
            if self.number != self.number:  # "nan" sorts as text
                raise ValueError
            self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        except ValueError:
            self.number = None

    def __lt__(self, other):
        # Compare here, never via the base class: on some Qt versions the base class calls
        # back into this method, which loops until Python stops it ("maximum recursion depth").
        mine, theirs = self.number, getattr(other, "number", None)
        if mine is not None and theirs is not None:
            return mine < theirs
        if mine is not None:
            return True   # numbers sort before text
        if theirs is not None:
            return False
        return self.text().lower() < other.text().lower()


def write_csv(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, restval="")
        writer.writeheader()
        writer.writerows(rows)


class TablePanel(QWidget):
    """One table built from the same CSV file of every finished series, with a leading Case column."""

    def __init__(self, file_name: str, default_save_name: str, keep_columns: list[str] | None = None):
        super().__init__()
        self.file_name = file_name
        self.default_save_name = default_save_name
        self.keep_columns = keep_columns  # None: all columns
        self.entries: list[tuple[str, Path]] = []  # (case label, series folder)
        self.selected: str | None = None
        self.columns: list[str] = []
        self.rows: list[dict[str, str]] = []
        self._cache: dict[Path, tuple[float, list[str], list[dict[str, str]]]] = {}

        self.only_selected = QCheckBox("Only the selected series")
        self.only_selected.toggled.connect(self._fill)
        self.summary = QLabel()
        save = QPushButton("Download CSV…")
        save.clicked.connect(self.save)
        top = QHBoxLayout()
        top.addWidget(self.only_selected)
        top.addWidget(self.summary)
        top.addStretch(1)
        top.addWidget(save)

        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeader().sortIndicatorChanged.connect(lambda *_: QTimer.singleShot(0, self._relabel_rows))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)

    def refresh(self, entries: list[tuple[str, Path]], selected: str | None):
        self.entries, self.selected = entries, selected
        if self.isVisible():
            self._fill()

    def showEvent(self, event):
        super().showEvent(event)
        self._fill()

    def _read(self, folder: Path):
        path = folder / self.file_name
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return [], []
        cached = self._cache.get(path)
        if cached is None or cached[0] != mtime:
            columns, rows = read_csv(path)
            self._cache[path] = cached = (mtime, columns, rows)
        return cached[1], cached[2]

    def _fill(self):
        entries = self.entries
        if self.only_selected.isChecked():
            entries = [e for e in entries if e[0] == self.selected]
        self.columns, self.rows = ["Case"], []
        for name, folder in entries:
            columns, rows = self._read(folder)
            if self.keep_columns is not None:
                columns = [c for c in columns if c in self.keep_columns]
            self.columns += [c for c in columns if c not in self.columns]
            self.rows += [{"Case": name, **{c: row.get(c, "") for c in columns}} for row in rows]

        self.table.setSortingEnabled(False)
        self.table.clear()
        self.table.setColumnCount(len(self.columns))
        self.table.setRowCount(len(self.rows))
        self.table.setHorizontalHeaderLabels(self.columns)
        for r, row in enumerate(self.rows):
            for c, column in enumerate(self.columns):
                self.table.setItem(r, c, NumericItem(str(row.get(column, ""))))
        self.table.setColumnHidden(0, True)  # "Case" is shown as the row label instead
        self._relabel_rows()
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()
        n_cases = len({row["Case"] for row in self.rows})
        self.summary.setText(f"{len(self.rows)} rows from {n_cases} series" if self.rows else "No results yet")

    def _relabel_rows(self):
        """Row labels (case and class) stay visible while scrolling sideways through hundreds of columns.
        They are rebuilt after sorting, because Qt does not move row labels with the rows."""
        segment = self.columns.index("Segment Name") if "Segment Name" in self.columns else None
        for r in range(self.table.rowCount()):
            case = self.table.item(r, 0).text() if self.table.item(r, 0) else ""
            name = self.table.item(r, segment).text() if segment is not None and self.table.item(r, segment) else ""
            self.table.setVerticalHeaderItem(r, QTableWidgetItem(f"{case}  ·  {name}" if name else case))

    def save(self):
        if not self.rows:
            QMessageBox.information(self, "Nothing to save", "Process at least one series first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save table", self.default_save_name, "CSV files (*.csv)")
        if path:
            write_csv(Path(path), self.columns, self.rows)
