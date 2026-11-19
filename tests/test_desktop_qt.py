from __future__ import annotations

import os
import threading
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QObject, Slot
from PySide6.QtWidgets import QApplication

from interfaces.desktop.approval_dialog import ApprovalDialog
from interfaces.desktop.workers import (
    ApprovalBridge,
    PendingApproval,
    save_ollama_settings,
)
from security.approval import ApprovalRequest, ApprovalResponse

_APP = None


class _ApprovalReceiver(QObject):
    def __init__(self):
        super().__init__()
        self.pending = None

    @Slot(object)
    def receive(self, pending):
        self.pending = pending


def _application():
    global _APP
    if _APP is None:
        _APP = QApplication.instance() or QApplication([])
    return _APP


def _request():
    return ApprovalRequest(
        approval_id="approval-1",
        action='create_note arguments={"title":"plan","content":"..."}',
        target_resource="agent_notes/plan",
        potential_impact="Creates a new note.",
    )


def test_approval_bridge_returns_exact_user_decision_on_qt_thread():
    app = _application()
    bridge = ApprovalBridge(timeout_seconds=3)
    receiver = _ApprovalReceiver()
    bridge.approval_requested.connect(receiver.receive)
    result = []
    thread = threading.Thread(
        target=lambda: result.append(bridge.request_approval(_request()))
    )
    thread.start()
    deadline = time.monotonic() + 2
    while receiver.pending is None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert receiver.pending is not None
    receiver.pending.resolve("approve")
    thread.join(timeout=1)
    assert result == [ApprovalResponse(approval_id="approval-1", decision="approve")]


def test_approval_timeout_and_dialog_close_deny():
    app = _application()
    bridge = ApprovalBridge(timeout_seconds=1)
    result = []
    thread = threading.Thread(
        target=lambda: result.append(bridge.request_approval(_request()))
    )
    thread.start()
    thread.join(timeout=2)
    assert result == [ApprovalResponse(approval_id="approval-1", decision="deny")]

    pending = PendingApproval(_request(), timeout_seconds=10)
    dialog = ApprovalDialog(pending)
    dialog.close()
    assert pending._event.is_set()
    assert pending._decision == "deny"
    dialog.deleteLater()
    app.sendPostedEvents(dialog, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_approval_cannot_be_approved_after_deadline():
    pending = PendingApproval(_request(), timeout_seconds=1)
    time.sleep(1.05)

    assert not pending.resolve("approve")
    assert pending._event.is_set()
    assert pending._decision == "deny"


def test_save_model_settings_preserves_security_configuration(tmp_path):
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "security:\n  allowed_roots:\n    - /tmp/allowed\n  approval_policy: always\n",
        encoding="utf-8",
    )
    settings = save_ollama_settings(
        "http://127.0.0.1:11434",
        "test-model:latest",
        config_path,
    )

    assert settings.ollama.model == "test-model:latest"
    assert settings.security.approval_policy == "always"
    assert [str(path) for path in settings.security.allowed_roots] == ["/tmp/allowed"]
    assert config_path.stat().st_mode & 0o777 == 0o600
