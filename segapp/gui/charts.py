"""A stacked bar of the density classes (% of lung) for the selected series."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..engine.settings import SEGMENT_NAMES
from .style import label_color


class ClassBar(QWidget):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.percents: dict[int, float] = {}
        self.volumes: dict[int, float] = {}
        self.setMinimumHeight(112)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_rows(self, title: str, rows: list[dict[str, str]]):
        """`rows` are the summary.csv rows of one series."""
        self.title, self.percents, self.volumes = title, {}, {}
        for row in rows:
            try:
                label = int(row.get("Segment Label") or 0)
                self.percents[label] = float(row.get("Percent_of_lung") or 0)
                self.volumes[label] = float(row.get("Volume_mL") or 0)
            except ValueError:
                continue
        self.update()

    def clear(self):
        self.set_rows("", [])

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        width = self.width() - 24
        x0, y0 = 12, 8
        bold = QFont(self.font())
        bold.setBold(True)
        painter.setFont(bold)
        if not self.percents:
            painter.setPen(QColor("#888"))
            painter.drawText(QRectF(x0, y0, width, 24), Qt.AlignLeft | Qt.AlignVCenter,
                             "Select a finished series to see its class breakdown.")
            return
        painter.setPen(QColor("#333"))
        painter.drawText(QRectF(x0, y0, width, 22), Qt.AlignLeft | Qt.AlignVCenter, self.title)

        # The bar: each class's share of the lung.
        bar = QRectF(x0, y0 + 28, width, 26)
        x = bar.left()
        total = sum(self.percents.get(label, 0) for label in SEGMENT_NAMES) or 1.0
        for label in SEGMENT_NAMES:
            share = self.percents.get(label, 0) / total
            segment = QRectF(x, bar.top(), bar.width() * share, bar.height())
            painter.fillRect(segment, QColor(*label_color(label)))
            x += segment.width()
        painter.setPen(QColor("#bbb"))
        painter.drawRect(bar)

        # Legend under the bar.
        painter.setFont(self.font())
        x, y = x0, bar.bottom() + 10
        for label, name in SEGMENT_NAMES.items():
            text = f"{name}: {self.percents.get(label, 0):.1f}% ({self.volumes.get(label, 0):.0f} mL)"
            text_width = painter.fontMetrics().horizontalAdvance(text) + 34
            if x + text_width > x0 + width:
                x, y = x0, y + 20
            painter.fillRect(QRectF(x, y + 4, 12, 12), QColor(*label_color(label)))
            painter.setPen(QColor("#333"))
            painter.drawText(QRectF(x + 18, y, text_width, 20), Qt.AlignLeft | Qt.AlignVCenter, text)
            x += text_width
        self.setMinimumHeight(int(y + 28))
