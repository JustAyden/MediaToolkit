"""Generate assets/icon.ico (a simple download-arrow icon) using PySide6 only."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPolygonF


def main() -> int:
    app = QGuiApplication(sys.argv)
    size = 256
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0, QColor("#3b82f6"))
    gradient.setColorAt(1, QColor("#1e3a8a"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(gradient))
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 48, 48)
    p.setBrush(QColor("white"))
    p.drawRect(QRectF(108, 50, 40, 86))
    p.drawPolygon(QPolygonF([QPointF(64, 128), QPointF(192, 128), QPointF(128, 198)]))
    p.drawRoundedRect(QRectF(60, 208, 136, 16), 8, 8)
    p.end()
    out = Path(__file__).resolve().parent / "assets" / "icon.ico"
    out.parent.mkdir(exist_ok=True)
    if not image.save(str(out), "ICO"):
        print("Could not write the .ico file", file=sys.stderr)
        return 1
    print(f"Wrote {out}")
    del app
    return 0


if __name__ == "__main__":
    sys.exit(main())
