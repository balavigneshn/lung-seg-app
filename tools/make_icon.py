"""Make assets/logo.ico (for the .exe, shortcut and installer) from assets/logo.svg.

    uv run python tools/make_icon.py
"""

import io
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 24, 32, 48, 64, 128, 256)


def render(svg: bytes, size: int) -> Image.Image:
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg)).render(painter, QRectF(0, 0, size, size))
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return Image.open(io.BytesIO(bytes(buffer.data()))).convert("RGBA")


def main():
    global _app  # needed for rendering; kept alive for the whole run
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    svg = (ROOT / "assets" / "logo.svg").read_bytes()
    images = [render(svg, size) for size in SIZES]
    images[-1].save(ROOT / "assets" / "logo.ico", format="ICO", sizes=[(s, s) for s in SIZES],
                    append_images=images[:-1])
    images[-1].save(ROOT / "assets" / "logo.png")
    print("wrote assets/logo.ico and assets/logo.png")


if __name__ == "__main__":
    main()
