"""The Midnight theme's night sky: stars, sparkles, soft glows and a crescent moon.

The sky is rendered once into a pixmap and then only copied to the screen, so it costs
practically nothing while downloads update the window. Nothing is animated.
"""

from __future__ import annotations

import random
from typing import Optional

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

SKY_WIDTH, SKY_HEIGHT = 2560, 1600   # covers large windows; smaller ones show the top-left part
SKY_SEED = 7                         # fixed, so the stars never jump around between launches
_TINTS = ("#FFFFFF", "#E9DDFF", "#C4B5FD", "#BFD7FF")


def _sparkle(painter: QPainter, center: QPointF, radius: float, color: QColor) -> None:
    """A four-pointed twinkle star."""
    x, y, pinch = center.x(), center.y(), radius * 0.18
    path = QPainterPath(QPointF(x, y - radius))
    path.quadTo(x + pinch, y - pinch, x + radius, y)
    path.quadTo(x + pinch, y + pinch, x, y + radius)
    path.quadTo(x - pinch, y + pinch, x - radius, y)
    path.quadTo(x - pinch, y - pinch, x, y - radius)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPath(path)


def _glow(painter: QPainter, center: QPointF, radius: float, color: str, alpha: int) -> None:
    inner = QColor(color)
    inner.setAlpha(alpha)
    outer = QColor(color)
    outer.setAlpha(0)
    gradient = QRadialGradient(center, radius)
    gradient.setColorAt(0.0, inner)
    gradient.setColorAt(1.0, outer)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawEllipse(center, radius, radius)


def render_sky(width: int = SKY_WIDTH, height: int = SKY_HEIGHT, dpr: float = 1.0,
               seed: int = SKY_SEED) -> QImage:
    """Stars and nebula glows on a transparent image (the gradient comes from the theme)."""
    image = QImage(int(width * dpr), int(height * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(dpr)
    image.fill(Qt.GlobalColor.transparent)
    rng = random.Random(seed)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    for x, y, r, color, alpha in ((760, 90, 340, "#7C3AED", 46), (90, 640, 300, "#4338CA", 34),
                                  (880, 760, 360, "#A21CAF", 24), (1700, 500, 520, "#6D28D9", 30)):
        _glow(painter, QPointF(x, y), r, color, alpha)

    area = width * height
    painter.setPen(Qt.PenStyle.NoPen)
    for _ in range(area // 4200):                      # faint, tiny stars
        color = QColor(rng.choice(_TINTS))
        color.setAlpha(rng.randint(40, 150))
        painter.setBrush(color)
        radius = rng.uniform(0.5, 1.1)
        painter.drawEllipse(QPointF(rng.uniform(0, width), rng.uniform(0, height)), radius, radius)

    for _ in range(area // 45000):                     # brighter stars with a soft halo
        center = QPointF(rng.uniform(0, width), rng.uniform(0, height))
        tint = rng.choice(_TINTS)
        _glow(painter, center, rng.uniform(4, 7), tint, 80)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tint))
        radius = rng.uniform(1.0, 1.7)
        painter.drawEllipse(center, radius, radius)

    for _ in range(area // 110000):                    # four-pointed sparkles
        color = QColor(rng.choice(_TINTS))
        color.setAlpha(rng.randint(130, 230))
        _sparkle(painter, QPointF(rng.uniform(0, width), rng.uniform(0, height)), rng.uniform(3.5, 8), color)
    painter.end()
    return image


def _draw_moon(painter: QPainter, center: QPointF, radius: float) -> None:
    _glow(painter, center, radius * 3.2, "#C4B5FD", 70)
    disc = QPainterPath()
    disc.addEllipse(center, radius, radius)
    bite = QPainterPath()
    bite.addEllipse(center + QPointF(radius * 0.52, -radius * 0.34), radius * 0.9, radius * 0.9)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#EDE5FF"))
    painter.drawPath(disc.subtracted(bite))


class StarfieldWidget(QWidget):
    """A container that paints the night sky behind its children when enabled."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._enabled = False
        self._sky: Optional[QPixmap] = None

    @property
    def stars_enabled(self) -> bool:
        return self._enabled

    def set_stars(self, enabled: bool) -> None:
        if enabled != self._enabled:
            self._enabled = enabled
            self.update()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        if not self._enabled:
            return
        dpr = self.devicePixelRatioF()
        if self._sky is None or self._sky.devicePixelRatio() != dpr:
            self._sky = QPixmap.fromImage(render_sky(dpr=dpr))
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._sky)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # The moon sits in the empty part of the header, between the title and the theme picker.
        _draw_moon(painter, QPointF(self.width() * 0.60, 44), 15)
