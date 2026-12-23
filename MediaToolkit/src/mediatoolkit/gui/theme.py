"""Themes (Dark, Light, Blue, Red, Midnight) and a style that draws crisp, theme-coloured controls."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, QSettings, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle, QStyleOption

from ..paths import app_data_dir

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Palette:
    """Colours of one theme.

    Fields without a ``_css`` suffix must be plain ``#rrggbb`` (they feed QPalette);
    ``*_css`` and ``outline_soft`` may be any style-sheet colour, including translucent ones.
    """

    bg: str
    surface: str
    field: str
    outline: str
    text: str
    muted: str
    primary: str
    on_primary: str
    primary_hover: str
    container: str
    on_container: str
    on_secondary_container: str
    error: str
    disabled_text: str
    window_css: str
    card_css: str
    field_css: str
    outline_soft: str
    secondary_container: str
    disabled_bg: str


def _palette(**kw: str) -> Palette:
    kw.setdefault("window_css", kw["bg"])
    kw.setdefault("card_css", kw["surface"])
    kw.setdefault("field_css", kw["field"])
    kw.setdefault("disabled_bg", kw["field"])
    return Palette(**kw)


@dataclass(frozen=True)
class Theme:
    key: str
    name: str
    dark: bool
    palette: Palette
    stars: bool = False   # paint a night sky behind the window


_THEME_LIST = (
    Theme("dark", "Dark", True, _palette(
        bg="#141218", surface="#1D1B20", field="#2B2930", outline="#938F99", text="#E6E0E9",
        muted="#CAC4D0", primary="#D0BCFF", on_primary="#381E72", primary_hover="#DCCCFF",
        container="#4F378B", on_container="#EADDFF", on_secondary_container="#E8DEF8",
        error="#F2B8B5", disabled_text="#6F6B75", outline_soft="#36343B", secondary_container="#4A4458")),
    Theme("light", "Light", False, _palette(
        bg="#FEF7FF", surface="#F3EDF7", field="#ECE6F0", outline="#79747E", text="#1D1B20",
        muted="#49454F", primary="#6750A4", on_primary="#FFFFFF", primary_hover="#7965AF",
        container="#EADDFF", on_container="#21005D", on_secondary_container="#1D192B",
        error="#B3261E", disabled_text="#A8A3AD", outline_soft="#D9D2DE", secondary_container="#E8DEF8",
        disabled_bg="#E6E0E9")),
    Theme("blue", "Blue", True, _palette(
        bg="#0A1220", surface="#111C30", field="#18263F", outline="#6F86A8", text="#E6EEFB",
        muted="#9FB3D1", primary="#4C9AFF", on_primary="#04213F", primary_hover="#75B2FF",
        container="#1D4F91", on_container="#D6E8FF", on_secondary_container="#D3E3FD",
        error="#FFB4AB", disabled_text="#5D7090", outline_soft="#233556", secondary_container="#1E3358")),
    Theme("red", "Red", True, _palette(
        bg="#150B0D", surface="#211215", field="#2D191D", outline="#A08589", text="#F6E7E8",
        muted="#C8A9AC", primary="#FF5A5F", on_primary="#3B0508", primary_hover="#FF7B7F",
        container="#8C1D24", on_container="#FFDAD9", on_secondary_container="#FFDADA",
        error="#FFD0A8", disabled_text="#7B5F63", outline_soft="#3D2428", secondary_container="#4A262A")),
    Theme("midnight", "Midnight", True, _palette(
        bg="#0E0818", surface="#1A1030", field="#241743", outline="#8B7BB8", text="#EFE9FB",
        muted="#B7A9D6", primary="#A78BFA", on_primary="#1E0B4B", primary_hover="#C4B5FD",
        container="#5B34B5", on_container="#EDE5FF", on_secondary_container="#E3D8FF",
        error="#F2B8B5", disabled_text="#6A5C8C",
        window_css="qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #2E1065, stop:0.5 #14082A, stop:1 #040207)",
        card_css="rgba(255, 255, 255, 0.055)", field_css="rgba(255, 255, 255, 0.08)",
        outline_soft="rgba(255, 255, 255, 0.12)", secondary_container="rgba(167, 139, 250, 0.20)",
        disabled_bg="rgba(255, 255, 255, 0.05)"), stars=True),
)
THEMES: Dict[str, Theme] = {t.key: t for t in _THEME_LIST}
DEFAULT_THEME = "dark"


def theme_choices() -> List[Tuple[str, str]]:
    """(key, display name) pairs in menu order."""
    return [(t.key, t.name) for t in _THEME_LIST]


def build_stylesheet(p: Palette, arrow: str = "", arrow_disabled: str = "") -> str:
    """The application style sheet; ``arrow`` / ``arrow_disabled`` are image paths for combo boxes."""
    arrows = ""
    if arrow:
        arrows = (f'QComboBox::down-arrow {{ image: url("{arrow}"); width: 14px; height: 14px; }}\n'
                  f'QComboBox::down-arrow:disabled {{ image: url("{arrow_disabled or arrow}"); }}\n')
    return f"""
QWidget {{ color: {p.text}; font-family: "Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", sans-serif; font-size: 10pt; }}
QMainWindow {{ background: {p.window_css}; }}
QDialog, QMessageBox {{ background-color: {p.bg}; }}
QLabel {{ background: transparent; }}
QLabel#appTitle {{ font-size: 21pt; font-weight: 700; }}
QLabel#muted {{ color: {p.muted}; }}
QLabel#sectionTitle {{ color: {p.muted}; font-size: 8.5pt; font-weight: 700; }}
QLabel#title {{ font-size: 14pt; font-weight: 600; }}
QLabel#percent {{ font-weight: 600; }}
QLabel#error {{ color: {p.error}; }}
QLabel#banner {{ background-color: {p.secondary_container}; color: {p.on_secondary_container};
                 padding: 10px 14px; border-radius: 12px; }}
QLabel#thumb {{ background-color: {p.field_css}; border-radius: 14px; color: {p.muted}; }}
QFrame#card {{ background-color: {p.card_css}; border: 1px solid {p.outline_soft}; border-radius: 18px; }}
QFrame#dropZone {{ background-color: {p.card_css}; border: 2px dashed {p.outline}; border-radius: 18px; }}
QFrame#dropZone[dragging="true"] {{ border-color: {p.primary}; background-color: {p.field_css}; }}

QPushButton {{ background-color: {p.primary}; color: {p.on_primary}; border: 1px solid transparent;
               border-radius: 19px; padding: 9px 24px; min-height: 22px; font-weight: 600; }}
QPushButton:hover {{ background-color: {p.primary_hover}; }}
QPushButton:pressed {{ background-color: {p.container}; color: {p.on_container}; }}
QPushButton:focus {{ border: 1px solid {p.on_container}; }}
QPushButton:disabled {{ background-color: {p.disabled_bg}; color: {p.disabled_text}; }}
QPushButton[variant="tonal"] {{ background-color: {p.secondary_container}; color: {p.on_secondary_container}; }}
QPushButton[variant="tonal"]:hover {{ background-color: {p.container}; color: {p.on_container}; }}
QPushButton[variant="tonal"]:disabled {{ background-color: {p.disabled_bg}; color: {p.disabled_text}; }}
QPushButton[segment] {{ background-color: transparent; color: {p.muted}; border: 1px solid {p.outline_soft};
                        border-radius: 0; padding: 8px 22px; }}
QPushButton[segment="left"] {{ border-top-left-radius: 19px; border-bottom-left-radius: 19px; }}
QPushButton[segment="right"] {{ border-top-right-radius: 19px; border-bottom-right-radius: 19px; border-left-width: 0; }}
QPushButton[segment]:hover:!checked {{ background-color: {p.field_css}; color: {p.text}; }}
QPushButton[segment]:checked {{ background-color: {p.container}; color: {p.on_container}; border-color: {p.container}; }}
QPushButton[segment]:disabled {{ background-color: transparent; color: {p.disabled_text}; }}

QLineEdit, QComboBox {{ background-color: {p.field_css}; border: 1px solid {p.outline_soft}; border-radius: 12px;
                        padding: 8px 12px; min-height: 22px;
                        selection-background-color: {p.container}; selection-color: {p.on_container}; }}
QComboBox {{ padding-right: 36px; }}
QLineEdit:hover, QComboBox:hover {{ border-color: {p.outline}; }}
QLineEdit:focus, QComboBox:focus, QComboBox:on {{ border: 1px solid {p.primary}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {p.disabled_text}; background-color: {p.disabled_bg}; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 34px;
                        border: none; background: transparent; }}
{arrows}QComboBox QAbstractItemView {{ background-color: {p.surface}; border: 1px solid {p.outline_soft}; border-radius: 10px;
                               selection-background-color: {p.container}; selection-color: {p.on_container};
                               outline: none; padding: 4px; }}
QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 2px 10px; border-radius: 8px; }}
QComboBox QAbstractItemView::item:disabled {{ color: {p.disabled_text}; }}
QCheckBox {{ background: transparent; spacing: 10px; }}
QCheckBox:disabled {{ color: {p.disabled_text}; }}

QProgressBar {{ background-color: {p.field_css}; border: none; border-radius: 6px; min-height: 12px; max-height: 12px; }}
QProgressBar::chunk {{ border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.primary}, stop:1 {p.primary_hover}); }}

QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {p.muted}; padding: 8px 25px; margin: 4px 6px 8px 0;
                min-height: 18px; border: 1px solid transparent; border-radius: 16px; font-weight: 600; }}
QTabBar::tab:selected {{ background-color: {p.container}; color: {p.on_container}; }}
QTabBar::tab:hover:!selected {{ background-color: {p.field_css}; color: {p.text}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.outline_soft}; border-radius: 4px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {p.outline}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background-color: {p.surface}; color: {p.text}; border: 1px solid {p.outline}; padding: 5px; }}
"""


def _arrow_icons(theme: Theme) -> Tuple[str, str]:
    """Write small chevron PNGs for the combo boxes (normal and disabled) and return their paths.

    QSS-styled combo boxes cannot draw their own arrow, so each theme gets crisp 3x icons.
    Returns empty strings (arrow omitted) if the files cannot be written.
    """
    try:
        folder = app_data_dir() / "theme-icons"
        folder.mkdir(parents=True, exist_ok=True)
        paths = []
        for suffix, color in (("", theme.palette.muted), ("-disabled", theme.palette.disabled_text)):
            out = folder / f"arrow-{theme.key}{suffix}.png"
            image = QImage(42, 42, QImage.Format.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(color), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            path = QPainterPath(QPointF(10, 16))
            path.lineTo(21, 27)
            path.lineTo(32, 16)
            painter.drawPath(path)
            painter.end()
            if not image.save(str(out)):
                return "", ""
            paths.append(out.as_posix())
        return paths[0], paths[1]
    except OSError:
        logger.debug("Could not write combo arrow icons", exc_info=True)
        return "", ""


def build_palette(p: Palette) -> QPalette:
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: p.bg, QPalette.ColorRole.WindowText: p.text,
        QPalette.ColorRole.Base: p.field, QPalette.ColorRole.AlternateBase: p.surface,
        QPalette.ColorRole.Text: p.text, QPalette.ColorRole.Button: p.surface,
        QPalette.ColorRole.ButtonText: p.text, QPalette.ColorRole.ToolTipBase: p.surface,
        QPalette.ColorRole.ToolTipText: p.text, QPalette.ColorRole.Highlight: p.container,
        QPalette.ColorRole.HighlightedText: p.on_container, QPalette.ColorRole.Link: p.primary,
        QPalette.ColorRole.PlaceholderText: p.muted, QPalette.ColorRole.Mid: p.outline,
        QPalette.ColorRole.Accent: p.primary, QPalette.ColorRole.BrightText: p.on_primary,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(p.disabled_text))
    return pal


class ThemeStyle(QProxyStyle):
    """Fusion with crisp vector check boxes, radio buttons and combo arrows in theme colours."""

    SIZE = 20

    def __init__(self) -> None:
        super().__init__("Fusion")

    def pixelMetric(self, metric, option=None, widget=None):  # type: ignore[no-untyped-def]
        if metric in (QStyle.PixelMetric.PM_IndicatorWidth, QStyle.PixelMetric.PM_IndicatorHeight,
                      QStyle.PixelMetric.PM_ExclusiveIndicatorWidth, QStyle.PixelMetric.PM_ExclusiveIndicatorHeight):
            return self.SIZE
        return super().pixelMetric(metric, option, widget)

    def drawPrimitive(self, element, option, painter, widget=None):  # type: ignore[no-untyped-def]
        pe = QStyle.PrimitiveElement
        if element == pe.PE_IndicatorCheckBox:
            self._draw_check(option, painter)
        elif element == pe.PE_IndicatorRadioButton:
            self._draw_radio(option, painter)
        elif element == pe.PE_IndicatorArrowDown:
            self._draw_arrow(option, painter)
        else:
            super().drawPrimitive(element, option, painter, widget)

    # -- helpers --------------------------------------------------------------------------
    @staticmethod
    def _square(option: QStyleOption, inset: float = 2.0) -> QRectF:
        r = QRectF(option.rect)
        side = min(r.width(), r.height()) - 2 * inset
        return QRectF(r.center().x() - side / 2, r.center().y() - side / 2, side, side)

    @staticmethod
    def _begin(option: QStyleOption, painter: QPainter) -> Tuple[QColor, QColor, bool]:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        state = option.state
        if not state & QStyle.StateFlag.State_Enabled:
            painter.setOpacity(0.4)
        hover = bool(state & QStyle.StateFlag.State_MouseOver)
        accent = option.palette.color(QPalette.ColorRole.Accent)
        outline = accent if hover else option.palette.color(QPalette.ColorRole.Mid)
        return accent, outline, bool(state & QStyle.StateFlag.State_On)

    def _draw_check(self, option: QStyleOption, painter: QPainter) -> None:
        accent, outline, on = self._begin(option, painter)
        partial = bool(option.state & QStyle.StateFlag.State_NoChange)
        box = self._square(option)
        mark = option.palette.color(QPalette.ColorRole.BrightText)
        if on or partial:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            painter.drawRoundedRect(box, 6, 6)
            pen = QPen(mark, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            path = QPainterPath()
            x, y, s = box.x(), box.y(), box.width()
            if partial:
                path.moveTo(x + s * 0.28, y + s * 0.5)
                path.lineTo(x + s * 0.72, y + s * 0.5)
            else:
                path.moveTo(x + s * 0.24, y + s * 0.52)
                path.lineTo(x + s * 0.43, y + s * 0.71)
                path.lineTo(x + s * 0.77, y + s * 0.30)
            painter.drawPath(path)
        else:
            painter.setPen(QPen(outline, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(1, 1, -1, -1), 5, 5)
        painter.restore()

    def _draw_radio(self, option: QStyleOption, painter: QPainter) -> None:
        accent, outline, on = self._begin(option, painter)
        box = self._square(option)
        painter.setPen(QPen(accent if on else outline, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(box.adjusted(1, 1, -1, -1))
        if on:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            inner = box.width() * 0.28
            painter.drawEllipse(box.center(), inner, inner)
        painter.restore()

    def _draw_arrow(self, option: QStyleOption, painter: QPainter) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not option.state & QStyle.StateFlag.State_Enabled:
            painter.setOpacity(0.4)
        c = QRectF(option.rect).center()
        pen = QPen(option.palette.color(QPalette.ColorRole.PlaceholderText), 2,
                   Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        path = QPainterPath(QPointF(c.x() - 4.5, c.y() - 2))
        path.lineTo(c.x(), c.y() + 2.5)
        path.lineTo(c.x() + 4.5, c.y() - 2)
        painter.drawPath(path)
        painter.restore()


_style: Optional[ThemeStyle] = None   # kept alive for the lifetime of the app


def system_theme_key(app: QApplication) -> str:
    """Dark or Light, matching the Windows setting (used until the user picks a theme)."""
    return "light" if app.styleHints().colorScheme() == Qt.ColorScheme.Light else "dark"


def saved_theme_key(app: QApplication) -> str:
    key = str(QSettings("MediaToolkit", "MediaToolkit").value("theme", "") or "")
    return key if key in THEMES else system_theme_key(app)


def apply_theme(app: QApplication, key: str, *, remember: bool = False) -> str:
    """Switch the whole app to theme ``key`` (falls back to the default). Returns the key used."""
    global _style
    theme = THEMES.get(key) or THEMES[DEFAULT_THEME]
    if _style is None:
        _style = ThemeStyle()
        app.setStyle(_style)
    windows = app.topLevelWidgets()
    for w in windows:
        w.setUpdatesEnabled(False)       # repaint once at the end, not per widget
    try:
        hints = app.styleHints()
        if hasattr(hints, "setColorScheme"):   # makes the Windows title bar match the theme
            try:
                hints.setColorScheme(Qt.ColorScheme.Dark if theme.dark else Qt.ColorScheme.Light)
            except Exception:
                logger.debug("Could not set the colour scheme", exc_info=True)
        app.setPalette(build_palette(theme.palette))
        app.setStyleSheet(build_stylesheet(theme.palette, *_arrow_icons(theme)))
    finally:
        for w in windows:
            w.setUpdatesEnabled(True)
    if remember:
        QSettings("MediaToolkit", "MediaToolkit").setValue("theme", theme.key)
    return theme.key
