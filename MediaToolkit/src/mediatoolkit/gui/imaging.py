"""Image preparation that is safe to run on a worker thread (QImage only, no QPixmap)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPainterPath


def rounded_image(image: QImage, width: int, height: int, radius: int = 14, dpr: float = 1.0) -> QImage:
    """Scale ``image`` to fit width x height (logical pixels, aspect kept) with rounded corners."""
    scaled = image.scaled(int(width * dpr), int(height * dpr), Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    result = QImage(scaled.size(), QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(result.rect()), radius * dpr, radius * dpr)
    painter.setClipPath(path)
    painter.drawImage(0, 0, scaled)
    painter.end()
    result.setDevicePixelRatio(dpr)
    return result
