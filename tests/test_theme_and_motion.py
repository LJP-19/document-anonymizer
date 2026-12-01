"""0.45.0: light/dark toggle and the transition helpers."""
from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DOCANON_LLM", "0")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget  # noqa: E402

from app.ui import motion, theme  # noqa: E402

pytestmark = pytest.mark.usefixtures("isolated_home")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def _dark_after():
    yield
    motion.stop_all()
    theme.set_mode("dark")


def _pump(qapp, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.01)


def test_each_mode_has_every_token_and_rebuilds_the_stylesheet():
    assert set(theme.PALETTES["dark"]) == set(theme.PALETTES["light"])
    theme.set_mode("dark")
    dark = (theme.BG, theme.TEXT, theme.STYLESHEET)
    theme.set_mode("light")
    assert theme.MODE == "light" and theme.BG != dark[0] and theme.TEXT != dark[1]
    assert theme.BG in theme.STYLESHEET and dark[0] not in theme.STYLESHEET
    assert theme.type_color("PERSON") != theme._TYPE_COLORS["dark"]["PERSON"]
    theme.set_mode("nonsense")
    assert theme.MODE == "dark", "an unknown value falls back to dark"


def test_a_saved_choice_wins_over_the_system(monkeypatch):
    from app import settings

    settings.put("theme", "light")
    assert theme.preferred_mode() == "light"
    settings.put("theme", "dark")
    assert theme.preferred_mode() == "dark"


def test_the_header_toggle_switches_saves_and_restyles(qapp):
    from app import settings
    from app.ui.main_window import MainWindow

    window = MainWindow()
    window.show()
    start = theme.MODE
    window.toggle_theme()
    assert theme.MODE != start
    assert settings.get("theme") == theme.MODE
    assert window.styleSheet() == theme.STYLESHEET
    assert theme.BG in window.styleSheet()
    window.toggle_theme()
    assert theme.MODE == start
    _pump(qapp, 0.5)
    window.close()


def test_a_crossfade_leaves_nothing_behind(qapp):
    host = QWidget()
    host.resize(300, 200)
    QVBoxLayout(host).addWidget(QLabel("before"))
    host.show()
    _pump(qapp, 0.05)
    motion.crossfade(host, duration=60)
    overlay = host._crossfade_overlay
    assert overlay.isVisible()
    _pump(qapp, 0.4)
    import shiboken6

    assert not shiboken6.isValid(overlay) or not overlay.isVisible()
    host.close()


def test_reveal_opens_and_folds_a_panel(qapp):
    host = QWidget()
    layout = QVBoxLayout(host)
    panel = QLabel("panel")
    panel.setVisible(False)
    layout.addWidget(panel)
    host.show()
    motion.reveal(panel, True, 120, duration=50)
    _pump(qapp, 0.3)
    assert panel.isVisible() and panel.maximumHeight() == 120
    motion.reveal(panel, False, 120, duration=50)
    _pump(qapp, 0.3)
    assert not panel.isVisible()
    host.close()


def test_glow_removes_its_effect_and_never_replaces_another(qapp):
    from PySide6.QtWidgets import QGraphicsOpacityEffect

    w = QLabel("card")
    w.show()
    motion.glow(w, theme.OK, duration=60)
    assert w.graphicsEffect() is not None
    _pump(qapp, 0.3)
    assert w.graphicsEffect() is None
    other = QGraphicsOpacityEffect(w)
    w.setGraphicsEffect(other)
    motion.glow(w, theme.OK)
    assert w.graphicsEffect() is other, "a fade in progress must not be replaced"
    w.close()
