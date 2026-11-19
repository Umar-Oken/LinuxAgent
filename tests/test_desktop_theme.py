from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QPushButton

from interfaces.desktop.theme import TOKENS, apply_theme

_APP = None


def _application() -> QApplication:
    global _APP
    if _APP is None:
        _APP = QApplication.instance() or QApplication([])
    return _APP


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_theme_palette_and_offscreen_screenshot(mode, tmp_path):
    app = _application()
    system_palette = QPalette()
    system_mode = "dark" if mode == "light" else "light"
    system_palette.setColor(
        QPalette.ColorRole.Window, QColor(TOKENS[system_mode]["bg"])
    )
    system_palette.setColor(
        QPalette.ColorRole.WindowText, QColor(TOKENS[system_mode]["ink"])
    )
    app.setPalette(system_palette)
    apply_theme(app, mode)

    assert app.palette().color(QPalette.ColorRole.Window).name() == TOKENS[mode]["bg"]
    assert (
        app.palette().color(QPalette.ColorRole.WindowText).name() == TOKENS[mode]["ink"]
    )
    assert app.palette().color(QPalette.ColorRole.Base).name() == TOKENS[mode]["surf"]
    stylesheet = app.styleSheet()
    for selector in (
        "QWidget",
        "QLabel",
        "QPushButton",
        "QTextBrowser",
        "QPlainTextEdit",
        "QLineEdit",
        "QComboBox",
        "QListWidget",
        "QTableWidget",
        "QScrollArea",
    ):
        assert selector in stylesheet
    assert TOKENS[mode]["ink"] in stylesheet

    sample = QPlainTextEdit()
    sample.setPlainText(f"{mode} mode")
    sample.resize(260, 100)
    sample.show()
    app.processEvents()
    screenshot = tmp_path / f"{mode}.png"
    assert sample.grab().save(str(screenshot))
    assert screenshot.stat().st_size > 500
    sample.close()


class _ImmediateDiagnostics(QObject):
    completed = Signal(object)
    failed = Signal(str)
    done = Signal()

    def __init__(self, _host, model, _timeout):
        super().__init__()
        self.model = model

    @Slot()
    def run(self):
        self.completed.emit(
            {
                "models": [self.model],
                "configured_model": self.model,
                "capabilities": None,
                "capability_error": None,
            }
        )
        self.done.emit()


def test_workspace_controls_paths_status_and_auto_diagnostics(monkeypatch, tmp_path):
    app = _application()
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("AGENT_SECURITY_ALLOWED_ROOTS", f'["{tmp_path}"]')

    import interfaces.desktop.main_window as desktop_ui

    monkeypatch.setattr(desktop_ui, "DiagnosticsWorker", _ImmediateDiagnostics)
    window = desktop_ui.MainWindow()
    window._set_theme("light")
    window.show()
    window._check_diagnostics()
    deadline = time.monotonic() + 3
    while window._diagnostics_thread is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()

    assert str(tmp_path) in window.workspace_description.text()
    assert isinstance(window.composer, QPlainTextEdit)
    suggestions = window.findChildren(QPushButton, "suggestionButton")
    assert len(suggestions) == 4
    suggestions[0].click()
    assert window.composer.toPlainText() == suggestions[0].text()
    assert window.model_badge.text().startswith("● Connected")
    assert window.settings_model_badge.text().startswith("Connected")
    assert window.approval_badge.text() == "No pending approvals"
    window._set_model_status("missing", "model-not-installed")
    assert window.model_badge.objectName() == "statusWarn"
    assert window.settings_model_badge.objectName() == "statusWarn"
    window._set_model_status("unreachable", "gemma4:e2b-it-qat")
    assert window.model_badge.objectName() == "statusError"
    assert window.settings_model_badge.objectName() == "statusError"
    window._set_model_status("connected", "gemma4:e2b-it-qat")
    assert all(
        button.objectName() and (button.text().strip() or not button.icon().isNull())
        for button in window.findChildren(QPushButton)
    )

    window._set_theme("dark")
    dark_screenshot = tmp_path / "workspace-dark.png"
    assert window.grab().save(str(dark_screenshot))
    window._set_theme("light")
    light_screenshot = tmp_path / "workspace-light.png"
    assert window.grab().save(str(light_screenshot))
    assert dark_screenshot.stat().st_size > 500
    assert light_screenshot.stat().st_size > 500
    window.close()
    app.processEvents()
