"""Slice viewer and 3D viewer."""

import os

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QStackedWidget,
    QVBoxLayout, QWidget,
)

from .loading import LUNG_SHELL, CaseView
from .style import WINDOWS, label_color, label_name, placeholder_label

pg.setConfigOptions(imageAxisOrder="row-major", antialias=True)


class SliceViewBox(pg.ViewBox):
    """Mouse wheel scrolls slices (Ctrl + wheel zooms), as in most radiology viewers."""
    scrolled = Signal(int)

    def wheelEvent(self, ev, axis=None):
        if ev.modifiers() & Qt.ControlModifier:
            super().wheelEvent(ev, axis)
        else:
            self.scrolled.emit(-1 if ev.delta() > 0 else 1)
            ev.accept()


class SliceViewer(QWidget):
    def __init__(self):
        super().__init__()
        self.view: CaseView | None = None
        self.image = self.mask = None

        self.box = SliceViewBox(lockAspect=True, invertY=True, enableMenu=False)
        self.canvas = pg.GraphicsView(background="#0b0e10")
        self.canvas.setCentralItem(self.box)
        self.ct_item, self.mask_item = pg.ImageItem(), pg.ImageItem()
        self.box.addItem(self.ct_item)
        self.box.addItem(self.mask_item)
        self.canvas.scene().sigMouseMoved.connect(self._show_cursor_value)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.valueChanged.connect(self._render)
        self.box.scrolled.connect(lambda step: self.slider.setValue(self.slider.value() + step))
        self.slice_label = QLabel()
        self.cursor_label = QLabel()
        self.cursor_label.setMinimumWidth(240)

        self.show_mask = QCheckBox("Show segmentation")
        self.show_mask.setChecked(True)
        self.show_mask.setShortcut(QKeySequence("M"))
        self.show_mask.toggled.connect(self._render)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setValue(45)
        self.opacity.valueChanged.connect(self._render)
        self.window_choice = QComboBox()
        self.window_choice.addItems(WINDOWS)
        self.window_choice.currentTextChanged.connect(self._render)
        fit = QPushButton("Fit to window")
        fit.clicked.connect(lambda: self.box.autoRange(padding=0.02))

        def heading(text):
            label = QLabel(text.upper())
            label.setObjectName("viewerHeading")
            return label

        controls = QFormLayout()
        controls.setVerticalSpacing(10)
        controls.addRow(heading("Display"))
        controls.addRow(self.show_mask)
        controls.addRow("Opacity", self.opacity)
        controls.addRow("Window", self.window_choice)
        controls.addRow(fit)
        controls.addRow(QLabel(""))
        controls.addRow(heading("Classes"))
        for label in range(1, 6):
            r, g, b = label_color(label)
            chip = QLabel(f"<span style='background-color: rgb({r},{g},{b}); color: rgb({r},{g},{b});'>"
                          f"&nbsp;&nbsp;&nbsp;&nbsp;</span>&nbsp;&nbsp;{label_name(label)}")
            controls.addRow(chip)
        controls.addRow(QLabel(""))
        controls.addRow(heading("Mouse"))
        hint = QLabel("Wheel: change slice\nCtrl + wheel: zoom\nDrag: pan\nM: show/hide segmentation")
        hint.setStyleSheet("color: #8b96a0;")
        controls.addRow(hint)
        side = QWidget()
        side.setLayout(controls)
        side.setFixedWidth(250)

        # Patient, study and series, written on the image.
        self.caption = QLabel(self.canvas)
        self.caption.setObjectName("caption")
        self.caption.move(10, 10)
        self.caption.hide()

        bottom = QHBoxLayout()
        bottom.addWidget(self.slider, 1)
        bottom.addWidget(self.slice_label)
        bottom.addWidget(self.cursor_label)
        left = QVBoxLayout()
        left.addWidget(self.canvas, 1)
        left.addLayout(bottom)
        content = QWidget()
        content.setObjectName("viewerPanel")
        content.setAttribute(Qt.WA_StyledBackground, True)
        row = QHBoxLayout(content)
        row.setContentsMargins(10, 10, 10, 8)
        row.addLayout(left, 1)
        row.addSpacing(8)
        row.addWidget(side)

        self.placeholder = placeholder_label()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.placeholder)
        self.stack.addWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.stack)

        self.lut = np.zeros((256, 4), dtype=np.uint8)

    def set_caption(self, text: str):
        self.caption.setText(text)
        self.caption.adjustSize()
        self.caption.setVisible(bool(text))

    def show_message(self, text: str):
        self.view = None
        self.image = self.mask = None
        self.placeholder.setText(text)
        self.stack.setCurrentIndex(0)

    def set_case(self, view: CaseView):
        self.view = view
        # Flip so slice 1 is the most superior (head first), as radiologists scroll.
        self.image, self.mask = view.image[::-1], view.mask[::-1]
        nz, ny, nx = self.image.shape
        sx, sy, _ = view.spacing
        rect = QRectF(0, 0, nx * sx, ny * sy)
        self.ct_item.setRect(rect)
        self.mask_item.setRect(rect)

        self.slider.blockSignals(True)
        self.slider.setRange(0, nz - 1)
        area = (self.mask > 0).sum(axis=(1, 2))
        self.slider.setValue(int(area.argmax()) if area.any() else nz // 2)
        self.slider.blockSignals(False)
        self.stack.setCurrentIndex(1)
        self._render()
        self.box.autoRange(padding=0.02)

    def _render(self):
        if self.view is None:
            return
        z = self.slider.value()
        level, width = WINDOWS[self.window_choice.currentText()]
        self.ct_item.setImage(self.image[z], autoLevels=False, levels=(level - width / 2, level + width / 2))

        alpha = round(self.opacity.value() * 2.55)
        for label in range(1, 256):
            self.lut[label] = (*label_color(label), alpha)
        self.mask_item.setImage(self.lut[self.mask[z]], autoLevels=False)
        self.mask_item.setVisible(self.show_mask.isChecked())
        self.slice_label.setText(f"Slice {z + 1} / {self.image.shape[0]}")

    def _show_cursor_value(self, scene_pos):
        if self.view is None:
            return
        pos = self.box.mapSceneToView(scene_pos)
        sx, sy, _ = self.view.spacing
        x, y, z = int(pos.x() // sx), int(pos.y() // sy), self.slider.value()
        _, ny, nx = self.image.shape
        if not (0 <= x < nx and 0 <= y < ny):
            self.cursor_label.setText("")
            return
        label = int(self.mask[z, y, x])
        text = f"HU {self.image[z, y, x]:.0f}"
        self.cursor_label.setText(text + (f"  ·  {label_name(label)}" if label else ""))


class MeshViewer(QWidget):
    """3D surfaces. The lung outline is see-through; dense classes are shown inside it."""

    # Shown when a case opens; the others can be ticked on.
    VISIBLE_AT_START = {LUNG_SHELL, 3, 4}

    def __init__(self):
        super().__init__()
        self.distance = 500.0
        self.gl_view = None  # created on first use; OpenGL can fail on some PCs
        self.gl_error = ""
        self.toggles = QHBoxLayout()
        reset = QPushButton("Reset view")
        reset.clicked.connect(self.reset_camera)
        hint = QLabel("Drag: rotate  ·  Wheel: zoom  ·  Ctrl + drag: pan")
        hint.setStyleSheet("color: #8b96a0;")

        top = QHBoxLayout()
        top.addLayout(self.toggles)
        top.addStretch(1)
        top.addWidget(hint)
        top.addWidget(reset)
        self.content = QWidget()
        self.content.setObjectName("viewerPanel")
        self.content.setAttribute(Qt.WA_StyledBackground, True)
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.addLayout(top)

        self.placeholder = placeholder_label()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.placeholder)
        self.stack.addWidget(self.content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.stack)

        if os.environ.get("SEGAPP_GRAPHICS") == "software":
            note = QLabel("Compatible 3D mode (drawn without the graphics chip): rotating may be slower.")
            note.setStyleSheet("color: #8b96a0;")
            self.content_layout.addWidget(note)
        # Create the 3D view now, while the window is not yet shown. Creating it later makes
        # Windows rebuild the whole window, which looks like the app closing and reopening.
        self._ensure_gl()

    def _ensure_gl(self) -> bool:
        if self.gl_view is not None:
            return True
        if self.gl_error:
            return False
        try:
            import pyqtgraph.opengl as gl

            self.gl = gl
            self.gl_view = gl.GLViewWidget()
            self.gl_view.setBackgroundColor("#0b0e10")
            self.content_layout.addWidget(self.gl_view, 1)
            return True
        except Exception as exc:  # missing OpenGL driver, remote desktop, etc.
            self.gl_error = f"{type(exc).__name__}: {exc}"
            return False

    def show_message(self, text: str):
        self.placeholder.setText(text)
        self.stack.setCurrentIndex(0)

    def set_case(self, view: CaseView):
        if not self._ensure_gl():
            self.show_message("The 3D view is not available on this computer (OpenGL could not start).\n\n"
                              f"The slices and tables still work.\n\n{self.gl_error}")
            return
        for item in list(self.gl_view.items):
            self.gl_view.removeItem(item)
        while self.toggles.count():
            self.toggles.takeAt(0).widget().deleteLater()
        if view.meshes is None:
            self.show_message("Building the 3D view…")
            return
        if not view.meshes:
            self.show_message("The segmentation is empty, so there is nothing to show in 3D.")
            return

        points = np.concatenate([m.vertices for m in view.meshes])
        lo, hi = points.min(axis=0), points.max(axis=0)
        centre = (lo + hi) / 2
        self.distance = float((hi - lo).max()) * 1.6
        # Draw the see-through lung outline last so the classes inside stay visible.
        for mesh in sorted(view.meshes, key=lambda m: m.label == LUNG_SHELL):
            r, g, b = label_color(mesh.label)
            shell = mesh.label == LUNG_SHELL
            item = self.gl.GLMeshItem(
                meshdata=self.gl.MeshData(vertexes=mesh.vertices - centre, faces=mesh.faces),
                smooth=True, shader="shaded",
                color=(r / 255, g / 255, b / 255, 0.18 if shell else 1.0),
                glOptions="translucent" if shell else "opaque",
            )
            visible = mesh.label in self.VISIBLE_AT_START
            item.setVisible(visible)
            self.gl_view.addItem(item)
            toggle = QCheckBox(label_name(mesh.label))
            toggle.setChecked(visible)
            toggle.toggled.connect(item.setVisible)
            text_color = "#cfd6dc" if shell else f"rgb({r},{g},{b})"
            toggle.setStyleSheet(f"color: {text_color}; font-weight: bold;")
            self.toggles.addWidget(toggle)
        self.stack.setCurrentIndex(1)
        self.reset_camera()

    def reset_camera(self):
        if self.gl_view is None:
            return
        # Coordinates are LPS. Looking from the front (camera on the anterior
        # side) puts the patient's left on screen right, the radiological convention.
        self.gl_view.setCameraPosition(pos=pg.Vector(0, 0, 0), distance=self.distance, elevation=10, azimuth=-90)
