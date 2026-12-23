"""Theme and progress-throttling logic (needs PySide6, but no visible window)."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from mediatoolkit.gui import theme, workers  # noqa: E402


def test_five_themes_in_menu_order():
    assert [n for _, n in theme.theme_choices()] == ["Dark", "Light", "Blue", "Red", "Midnight"]
    assert "gradient" in theme.THEMES["midnight"].palette.window_css


@pytest.mark.parametrize("key", list(theme.THEMES))
def test_style_sheet_is_well_formed(key):
    css = theme.build_stylesheet(theme.THEMES[key].palette, "a.png", "b.png")
    assert "{{" not in css and "}}" not in css and "{p." not in css
    assert css.count("{") == css.count("}")
    assert re.search(r'QComboBox::down-arrow \{ image: url\("a\.png"\)', css)


@pytest.mark.parametrize("key", list(theme.THEMES))
def test_palette_colors_are_real_colors(key):
    palette = theme.build_palette(theme.THEMES[key].palette)
    assert palette.color(palette.ColorRole.Accent).name().lower() == theme.THEMES[key].palette.primary.lower()


def test_qt_accepts_every_style_sheet():
    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    problems = []
    previous = qInstallMessageHandler(lambda _t, _c, msg: problems.append(msg))
    try:
        for key in theme.THEMES:
            theme.apply_theme(app, key)
            app.processEvents()
    finally:
        qInstallMessageHandler(previous)
    assert not [m for m in problems if "parse" in m.lower()]


def test_progress_reaching_the_window_is_throttled(monkeypatch):
    clock = {"t": 100.0}
    monkeypatch.setattr(workers.time, "monotonic", lambda: clock["t"])
    worker = workers.BaseWorker()
    seen = []
    worker.progress.connect(lambda p, m: seen.append((p, m)))
    for i in range(1000):                                   # a flood within one interval
        worker._report(10 + i / 1000, f"Downloading video  \u2022  {i} MiB")
    assert len(seen) == 1
    worker._report(11, "Downloading audio  \u2022  1 MiB")   # new stage: immediate
    worker._report(90, "Converting...  40%")
    worker._report(100, "Done")                             # completion is never dropped
    assert [m.split()[0] for _, m in seen] == ["Downloading", "Downloading", "Converting...", "Done"]
    clock["t"] += 1
    worker._report(50, "Converting...  50%")
    assert len(seen) == 5


def test_only_midnight_has_stars_and_the_sky_is_stable():
    from mediatoolkit.gui.starfield import render_sky

    assert [k for k, t in theme.THEMES.items() if t.stars] == ["midnight"]
    first, again = render_sky(300, 200), render_sky(300, 200)
    assert first == again                                   # stars never jump between launches
    assert any(first.pixelColor(x, y).alpha() for x in range(0, 300, 3) for y in range(0, 200, 3))
