"""Theme, colours, names and small shared widgets."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QStyle, QStyledItemDelegate

from ..engine.settings import SEGMENT_NAMES
from .loading import LUNG_SHELL

# Display windows as (level, width) in HU.
WINDOWS = {"Lung": (-600, 1500), "Mediastinum": (40, 400), "Bone": (400, 1800)}

CLASS_COLORS = {
    LUNG_SHELL: (200, 200, 200),
    1: (70, 130, 240),   # Air: blue
    2: (80, 190, 110),   # Healthy lungs: green
    3: (245, 200, 50),   # Ground glass opacity: yellow
    4: (230, 70, 55),    # Consolidation: red
    5: (175, 105, 225),  # Other dense tissue: purple
}

STATUS_COLORS = {"Running": "#2f7fd8", "Done": "#2e9a4f", "Check": "#d98a00", "Failed": "#d0453a"}

# Status labels in the lists: (text colour, background).
STATUS_PILLS = {
    "Done": ("#1e7b3c", "#e1f3e6"),
    "Check": ("#9a5b00", "#fcefd9"),
    "Failed": ("#b3261e", "#fbe3e1"),
    "Waiting": ("#56636f", "#eceff2"),
    "Running": ("#1d5fbf", "#e1ecfb"),
    "Cleared": ("#8a949e", "#f1f3f5"),
}

ACCENT = "#0e7c86"
STATUS_ROLE = Qt.UserRole + 1  # the status key a list row's pill shows

STYLESHEET = """
* { font-family: "Segoe UI", "Noto Sans", "DejaVu Sans", sans-serif; font-size: 10pt; color: #1f2933; }
QMainWindow, QDialog { background: #f4f6f8; }
QToolBar { background: #ffffff; border: none; border-bottom: 1px solid #dde3e8; padding: 6px 8px; spacing: 4px; }
QToolBar::separator { background: #e3e8ec; width: 1px; margin: 6px 8px; }
QToolBar QToolButton { padding: 6px 10px; border-radius: 6px; border: none; }
QToolBar QToolButton:hover { background: #eef2f5; }
QToolBar QToolButton:disabled { color: #a9b3bd; }
QToolBar QToolButton#primary { background: #0e7c86; color: white; font-weight: 600; padding: 6px 18px; }
QToolBar QToolButton#primary:hover { background: #0b6a73; }
QToolBar QToolButton#primary:disabled { background: #b8d8db; color: #f4f6f8; }
QPushButton { background: white; border: 1px solid #cfd8df; border-radius: 6px; padding: 6px 14px; }
QPushButton:hover { background: #eef6f7; border-color: #0e7c86; }
QPushButton:disabled { color: #a9b3bd; }
QPushButton#primary { background: #0e7c86; color: white; border: none; font-weight: 600; }
QPushButton#primary:hover { background: #0b6a73; }
QPushButton#primary:disabled { background: #b8d8db; color: #f4f6f8; }
QToolButton#flat { border: none; padding: 3px 8px; border-radius: 5px; color: #44505c; }
QToolButton#flat:hover { background: #e7edf1; }
QLineEdit, QComboBox { background: white; border: 1px solid #cfd8df; border-radius: 6px; padding: 5px 8px; }
QLineEdit:focus, QComboBox:focus { border-color: #0e7c86; }
QTreeWidget, QListWidget, QTableWidget { background: white; border: 1px solid #dde3e8; border-radius: 8px;
    alternate-background-color: #f8fafb; outline: 0; gridline-color: #edf1f4; }
QTreeView::item, QListView::item { padding: 5px 2px; border: none; }
QTreeView::item:hover, QListView::item:hover { background: #eef6f7; }
QTreeView::item:selected, QListView::item:selected, QTableView::item:selected { background: #d4edef; color: #1f2933; }
QHeaderView::section { background: #f4f6f8; color: #5b6773; border: none; border-bottom: 1px solid #dde3e8;
    border-right: 1px solid #edf1f4; padding: 6px 8px; font-weight: 600; }
QTableCornerButton::section { background: #f4f6f8; border: none; }
QTabWidget::pane { border: none; background: #f4f6f8; }
QTabBar::tab { background: transparent; padding: 9px 18px; margin-right: 2px; color: #6b7785;
    border: none; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: #0e7c86; border-bottom: 2px solid #0e7c86; font-weight: 600; }
QTabBar::tab:hover:!selected { color: #1f2933; }
QStatusBar { background: white; border-top: 1px solid #dde3e8; }
QStatusBar QLabel { color: #44505c; padding: 2px 6px; }
QProgressBar { background: #e6ebef; border: none; border-radius: 5px; max-height: 10px; color: transparent; }
QProgressBar::chunk { background: #0e7c86; border-radius: 5px; }
QLabel#sectionTitle { font-weight: 600; font-size: 10.5pt; }
QLabel#countPill { background: #e1eff1; color: #0e7c86; border-radius: 9px; padding: 1px 9px; font-weight: 600; }
QLabel#muted, QCheckBox#muted { color: #6b7785; }
QSplitter::handle { background: transparent; }
QScrollBar:vertical { background: transparent; width: 11px; margin: 2px; }
QScrollBar::handle:vertical { background: #c9d2da; border-radius: 4px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 2px; }
QScrollBar::handle:horizontal { background: #c9d2da; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSlider::groove:horizontal { height: 4px; background: #3a434c; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #2aa3ad; border-radius: 2px; }
QSlider::handle:horizontal { background: #e8edf1; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }
QMenu { background: white; border: 1px solid #dde3e8; padding: 4px; }
QMenu::item { padding: 6px 22px 6px 10px; border-radius: 4px; }
QMenu::item:selected { background: #e1f1f2; }
QMenu::icon { padding-left: 6px; }
QToolTip { background: #1f2933; color: white; border: none; padding: 6px 8px; }
QFrame#card { background: white; border: 1px solid #dde3e8; border-radius: 10px; }
QLabel#cardNumber { background: #0e7c86; color: white; border-radius: 14px; font-weight: 700; font-size: 11pt; }

/* The image viewers: dark, as in radiology viewers. */
QWidget#viewerPanel { background: #14181c; }
QWidget#viewerPanel QLabel, QWidget#viewerPanel QCheckBox { color: #cfd6dc; background: transparent; }
QWidget#viewerPanel QLabel#viewerHeading { color: #8b96a0; font-weight: 600; font-size: 9pt; }
QWidget#viewerPanel QComboBox { background: #20262c; color: #e8edf1; border: 1px solid #333c44; }
QWidget#viewerPanel QComboBox QAbstractItemView { background: #20262c; color: #e8edf1; }
QWidget#viewerPanel QPushButton { background: #20262c; color: #e8edf1; border: 1px solid #333c44; }
QWidget#viewerPanel QPushButton:hover { background: #2a323a; border-color: #2aa3ad; }
QLabel#caption { background: rgba(10, 12, 14, 170); color: #e8edf1; padding: 6px 10px; border-radius: 6px; }
QLabel#placeholder { color: #8a96a1; font-size: 13pt; background: #14181c; }
"""


def apply_theme(app: QApplication) -> None:
    """One consistent light theme, with teal (from the logo) as the accent colour."""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor("#f4f6f8"))
    palette.setColor(QPalette.Base, QColor("#ffffff"))
    palette.setColor(QPalette.AlternateBase, QColor("#f8fafb"))
    palette.setColor(QPalette.Text, QColor("#1f2933"))
    palette.setColor(QPalette.WindowText, QColor("#1f2933"))
    palette.setColor(QPalette.Button, QColor("#ffffff"))
    palette.setColor(QPalette.ButtonText, QColor("#1f2933"))
    palette.setColor(QPalette.Highlight, QColor("#d4edef"))
    palette.setColor(QPalette.HighlightedText, QColor("#1f2933"))
    palette.setColor(QPalette.ToolTipBase, QColor("#1f2933"))
    palette.setColor(QPalette.ToolTipText, QColor("#ffffff"))
    palette.setColor(QPalette.PlaceholderText, QColor("#8a96a1"))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)


class StatusPillDelegate(QStyledItemDelegate):
    """Draws a list row's status as a small coloured label ("Done", "Check", ...)."""

    def paint(self, painter: QPainter, option, index):
        key = index.data(STATUS_ROLE)
        if not key:
            super().paint(painter, option, index)
            return
        # Row background (hover, selection) as usual, then the pill.
        self.initStyleOption(option, index)
        option.text = ""
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, option, painter, option.widget)
        text = index.data(Qt.DisplayRole) or key
        fg, bg = STATUS_PILLS.get(key, STATUS_PILLS["Waiting"])
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        font = QFont(option.font)
        font.setPointSizeF(max(7.5, font.pointSizeF() - 1))
        font.setBold(True)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(text) + 18
        height = painter.fontMetrics().height() + 4
        rect = QRectF(option.rect.left() + 4, option.rect.center().y() - height / 2 + 1, width, height)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(rect, height / 2, height / 2)
        painter.setPen(QColor(fg))
        painter.drawText(rect, Qt.AlignCenter, text)
        painter.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setWidth(max(size.width() + 22, 84))
        return size

# Plain-language meaning of the lung-mask QC warnings.
QC_MESSAGES = {
    "EMPTY_MASK": "No lung was found.",
    "MISSING_LUNG_LABEL": "Only one lung was found.",
    "HIGHLY_UNBALANCED_LUNG_LABEL_VOLUMES": "One lung is less than 10% of the size of the other.",
    "UNEXPECTED_LABELS": "The lung mask has unexpected labels.",
}


def label_color(label: int) -> tuple[int, int, int]:
    return CLASS_COLORS.get(label, (128, 128, 128))


def label_name(label: int) -> str:
    if label == LUNG_SHELL:
        return "Lung outline"
    return SEGMENT_NAMES.get(label, f"Label {label}")


def qc_text(warnings: list[str]) -> str:
    lines = []
    for warning in warnings:
        key = warning.split(":", 1)[0]
        lines.append(QC_MESSAGES.get(key, warning))
    return "\n".join(lines)


def placeholder_label() -> QLabel:
    label = QLabel()
    label.setObjectName("placeholder")
    label.setAlignment(Qt.AlignCenter)
    label.setWordWrap(True)
    return label
