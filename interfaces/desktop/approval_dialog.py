"""Native Qt confirmation dialog for one exact, argument-bound operation."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from interfaces.desktop.workers import PendingApproval


class ApprovalDialog(QDialog):
    def __init__(self, pending: PendingApproval, parent=None) -> None:
        super().__init__(parent)
        self.pending = pending
        self.setWindowTitle("Linux Agent — approval required")
        self.setModal(True)
        self.setMinimumWidth(520)
        self.setWindowFlag(
            Qt.WindowType.WindowContextHelpButtonHint,
            False,
        )

        layout = QVBoxLayout(self)
        heading = QLabel("Review this operation")
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)
        layout.addWidget(QLabel("Tool action"))
        action = QPlainTextEdit(pending.request.action)
        action.setReadOnly(True)
        action.setMaximumHeight(100)
        layout.addWidget(action)
        tool_name = pending.request.action.split(" arguments=", maxsplit=1)[0]
        layout.addWidget(QLabel(f"Tool: {tool_name}"))
        layout.addWidget(QLabel("Permission: explicit user approval required"))
        layout.addWidget(QLabel(f"Target: {pending.request.target_resource}"))
        layout.addWidget(
            QLabel(f"Potential impact: {pending.request.potential_impact}")
        )
        self.countdown = QLabel()
        self.countdown.setObjectName("approvalCountdown")
        layout.addWidget(self.countdown)
        layout.addWidget(
            QLabel(
                "This approval applies only to the exact operation shown. "
                "Closing this dialog denies it."
            )
        )
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        deny = QPushButton("Deny")
        deny.setObjectName("dangerButton")
        approve = QPushButton("Approve this operation")
        approve.setObjectName("primaryButton")
        buttons.addWidget(deny)
        buttons.addWidget(approve)
        layout.addLayout(buttons)
        deny.clicked.connect(lambda: self._resolve("deny"))
        approve.clicked.connect(lambda: self._resolve("approve"))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self._update_countdown()
        self.timer.start(1000)
        deny.setFocus()

    def _tick(self) -> None:
        remaining = self.pending.expires_at - time.monotonic()
        if remaining <= 0:
            self.pending.resolve("deny")
            self.timer.stop()
            self.done(QDialog.DialogCode.Rejected)
            return
        self._update_countdown(math.ceil(remaining))

    def _update_countdown(self, seconds: int | None = None) -> None:
        remaining = self.pending.timeout_seconds if seconds is None else seconds
        self.countdown.setText(f"Time remaining: {remaining} seconds")

    def _resolve(self, decision: str) -> None:
        resolved = self.pending.resolve(decision)
        self.timer.stop()
        if decision == "approve" and not resolved:
            self.countdown.setText("Approval expired — denied")
        self.done(
            QDialog.DialogCode.Accepted
            if decision == "approve" and resolved
            else QDialog.DialogCode.Rejected
        )

    def closeEvent(self, event) -> None:
        self.pending.resolve("deny")
        self.timer.stop()
        event.accept()
