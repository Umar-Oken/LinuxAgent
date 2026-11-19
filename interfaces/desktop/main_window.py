"""Main PySide6 window for Linux Agent."""

from __future__ import annotations

import json
import threading
from typing import Any

from PySide6.QtCore import QSettings, Qt, QThread, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.agent_controller import AgentTaskResult
from core.config import get_config_path, get_data_dir
from interfaces.desktop.approval_dialog import ApprovalDialog
from interfaces.desktop.theme import apply_theme
from interfaces.desktop.workers import (
    ApprovalBridge,
    DesktopRuntime,
    DiagnosticsWorker,
    PendingApproval,
    TaskWorker,
    WorkflowWorker,
    compact_workflow_result,
    save_ollama_settings,
)
from storage.desktop_history import DesktopHistory


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Linux Agent")
        self.resize(1180, 780)
        self.setMinimumSize(820, 560)
        self.settings = QSettings("LinuxAgent", "LinuxAgent")
        self.approvals = ApprovalBridge()
        self.approvals.approval_requested.connect(self._show_approval)
        self.runtime = DesktopRuntime(self.approvals)
        self.history = DesktopHistory()
        self.conversation_id = self.history.create_conversation()
        self._active_thread: QThread | None = None
        self._active_worker: Any | None = None
        self._cancel_event: threading.Event | None = None
        self._close_requested = False
        self._busy = False
        self.pending_approval_count = 0
        self.live_activity: list[str] = []
        self._diagnostics_thread: QThread | None = None
        self._diagnostics_worker: DiagnosticsWorker | None = None
        self._workflow = None
        self._workflow_input_widgets: dict[str, QWidget] = {}
        self._workflow_previewed = False
        self._previewed_workflow_inputs: dict[str, object] | None = None
        self._tool_rows: list[QWidget] = []
        self._build_ui()
        self._set_theme(str(self.settings.value("theme", "light")))
        self._render_messages()
        self._show_workspace()
        QTimer.singleShot(0, self._check_diagnostics)

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("central")
        root = QHBoxLayout(central)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)
        self.setCentralWidget(central)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(205)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(12, 14, 12, 14)
        brand = QLabel("◈  Linux Agent")
        brand.setObjectName("brand")
        brand.setStyleSheet("font-size: 16px; font-weight: 700; padding: 4px 8px 14px")
        side.addWidget(brand)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, title in (
            ("workspace", "◉   Workspace"),
            ("workflows", "⤷   Workflows"),
            ("tools", "⚒   Tools"),
            ("history", "◷   History"),
            ("settings", "⚙   Settings"),
        ):
            button = self._button(title, "navButton")
            button.setProperty("active", False)
            button.clicked.connect(lambda checked=False, name=key: self._navigate(name))
            self.nav_buttons[key] = button
            side.addWidget(button)
        side.addStretch(1)
        self.model_badge = QLabel("● Checking Ollama…")
        self.model_badge.setObjectName("statusWarn")
        self.model_badge.setWordWrap(True)
        side.addWidget(self.model_badge)
        self.approval_badge = QLabel("No pending approvals")
        self.approval_badge.setObjectName("approvalStatus")
        side.addWidget(self.approval_badge)
        root.addWidget(sidebar)

        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        self.workspace_page = self._make_workspace()
        self.workflows_page = self._make_workflows()
        self.tools_page = self._make_tools()
        self.history_page = self._make_history()
        self.settings_page = self._make_settings()
        for page in (
            self.workspace_page,
            self.workflows_page,
            self.tools_page,
            self.history_page,
            self.settings_page,
        ):
            self.pages.addWidget(page)
        self._make_workflow_detail()
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._send_message)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._new_conversation)

    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(12)
        return page, layout

    @staticmethod
    def _title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("pageTitle")
        return label

    @staticmethod
    def _muted(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        label.setWordWrap(True)
        return label

    @staticmethod
    def _button(text: str, object_name: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(object_name)
        return button

    def _make_workspace(self) -> QWidget:
        page, layout = self._page()
        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.addWidget(self._title("Workspace"))
        roots = self.runtime.path_guard.allowed_roots
        root_summary = (
            ", ".join(str(root) for root in roots) or "No allowed folders configured"
        )
        self.workspace_description = self._muted(
            f"Tasks use the configured Linux Agent runtime. Allowed folders: {root_summary}"
        )
        heading.addWidget(self.workspace_description)
        header.addLayout(heading, 1)
        self.task_status = QLabel("Ready")
        self.task_status.setObjectName("muted")
        header.addWidget(self.task_status)
        layout.addLayout(header)

        self.chat_scroll = QScrollArea()
        self.chat_scroll.setWidgetResizable(True)
        self.chat_content = QWidget()
        self.chat_layout = QVBoxLayout(self.chat_content)
        self.chat_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.chat_layout.setSpacing(10)
        self.chat_scroll.setWidget(self.chat_content)
        layout.addWidget(self.chat_scroll, 1)
        self.composer = QPlainTextEdit()
        self.composer.setObjectName("chatComposer")
        self.composer.setMaximumHeight(132)
        self.composer.setPlaceholderText(
            "Ask Linux Agent…  (Ctrl+Enter to send, Enter for a new line)"
        )
        layout.addWidget(self.composer)
        actions = QHBoxLayout()
        self.send_button = self._button("Send", "primaryButton")
        self.send_button.clicked.connect(self._send_message)
        self.cancel_button = self._button("Cancel task", "dangerButton")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel_task)
        clear = self._button("Clear conversation", "secondaryButton")
        clear.clicked.connect(self._new_conversation)
        actions.addWidget(clear)
        actions.addStretch(1)
        actions.addWidget(self.cancel_button)
        actions.addWidget(self.send_button)
        layout.addLayout(actions)
        return page

    def _make_workflows(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._title("Workflows"))
        layout.addWidget(
            self._muted(
                "Registered declarative workflows. Preview does not execute tools; "
                "runs use the existing dispatcher and approval policy."
            )
        )
        self.workflow_list = QVBoxLayout()
        layout.addLayout(self.workflow_list)
        layout.addStretch(1)
        self._refresh_workflows()
        return page

    def _make_tools(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._title("Tools"))
        layout.addWidget(
            self._muted(
                "Read-only registry view. Disabled and unavailable tools are not presented as active."
            )
        )
        self.tools_scroll = QScrollArea()
        self.tools_scroll.setWidgetResizable(True)
        self.tools_content = QWidget()
        self.tools_layout = QVBoxLayout(self.tools_content)
        self.tools_scroll.setWidget(self.tools_content)
        layout.addWidget(self.tools_scroll, 1)
        self._refresh_tools()
        return page

    def _make_history(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._title("History"))
        layout.addWidget(
            self._muted(f"Stored locally at {get_data_dir()}/desktop-history.sqlite3")
        )
        self.history_list = QListWidget()
        layout.addWidget(self.history_list, 1)
        actions = QHBoxLayout()
        open_button = self._button("Open selected", "secondaryButton")
        open_button.clicked.connect(self._open_selected_history)
        delete_button = self._button("Delete selected", "dangerButton")
        delete_button.clicked.connect(self._delete_selected_history)
        actions.addWidget(open_button)
        actions.addWidget(delete_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        self._refresh_history()
        return page

    def _make_settings(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._title("Settings & diagnostics"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        model_form = QFormLayout()
        self.model_combo = QComboBox()
        self.model_combo.setObjectName("modelSelector")
        self.model_combo.setEditable(True)
        self.model_combo.addItem(self.runtime.settings.ollama.model)
        self.host_edit = QLineEdit(self.runtime.settings.ollama.host)
        self.host_edit.setObjectName("ollamaHost")
        model_form.addRow("Ollama model", self.model_combo)
        model_form.addRow("Ollama address", self.host_edit)
        body_layout.addLayout(model_form)
        model_actions = QHBoxLayout()
        check = self._button("Check connection and models", "secondaryButton")
        check.clicked.connect(self._check_diagnostics)
        self.save_settings_button = self._button(
            "Save Ollama settings", "secondaryButton"
        )
        self.save_settings_button.clicked.connect(self._save_settings)
        model_actions.addWidget(check)
        model_actions.addWidget(self.save_settings_button)
        body_layout.addLayout(model_actions)
        self.diagnostics_result = QLabel("Connection has not been checked.")
        self.diagnostics_result.setObjectName("muted")
        self.diagnostics_result.setWordWrap(True)
        body_layout.addWidget(self.diagnostics_result)
        self.settings_model_badge = QLabel("Checking Ollama…")
        self.settings_model_badge.setObjectName("statusWarn")
        body_layout.addWidget(self.settings_model_badge)

        details = QFormLayout()
        details.addRow("Config file", QLabel(str(get_config_path())))
        roots = ", ".join(str(path) for path in self.runtime.path_guard.allowed_roots)
        if not roots:
            roots = "None configured"
        roots_label = QLabel(roots)
        roots_label.setWordWrap(True)
        roots_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        details.addRow("Allowed folders", roots_label)
        details.addRow(
            "Approval policy",
            QLabel(
                f"{self.runtime.settings.security.approval_policy} (unchanged by desktop settings)"
            ),
        )
        details.addRow(
            "Execution limits",
            QLabel(
                f"{self.runtime.settings.agent.max_steps} steps · "
                f"{self.runtime.settings.agent.max_tool_calls} tool calls · "
                f"{self.runtime.settings.agent.max_task_seconds:g}s task limit"
            ),
        )
        details.addRow("Local history", QLabel(str(self.history.path)))
        body_layout.addLayout(details)
        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel("Appearance"))
        self.theme_combo = QComboBox()
        self.theme_combo.setObjectName("themeSelector")
        self.theme_combo.addItems(["Light", "Dark"])
        self.theme_combo.setCurrentText(
            "Dark" if self.settings.value("theme", "light") == "dark" else "Light"
        )
        self.theme_combo.currentTextChanged.connect(
            lambda value: self._set_theme(value.casefold())
        )
        theme_row.addWidget(self.theme_combo)
        body_layout.addLayout(theme_row)
        note = self._muted(
            "Changing allowed folders or approval policy requires editing the configuration "
            "file deliberately; this page never widens access or weakens policy."
        )
        body_layout.addWidget(note)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        return page

    def _make_workflow_detail(self) -> None:
        self.workflow_detail_page, self.workflow_detail_layout = self._page()
        self.workflow_detail_layout.addWidget(self._title("Workflow"))
        self.workflow_title = QLabel()
        self.workflow_title.setObjectName("pageTitle")
        self.workflow_description = self._muted("")
        self.workflow_detail_layout.addWidget(self.workflow_title)
        self.workflow_detail_layout.addWidget(self.workflow_description)
        self.workflow_form = QFormLayout()
        self.workflow_detail_layout.addLayout(self.workflow_form)
        self.workflow_status = self._muted("Preview before running this workflow.")
        self.workflow_detail_layout.addWidget(self.workflow_status)
        actions = QHBoxLayout()
        back = self._button("← Workflows", "secondaryButton")
        back.clicked.connect(lambda: self._navigate("workflows"))
        self.preview_button = self._button("Preview", "secondaryButton")
        self.preview_button.clicked.connect(self._preview_workflow)
        self.run_workflow_button = self._button("Run workflow", "primaryButton")
        self.run_workflow_button.setEnabled(False)
        self.run_workflow_button.clicked.connect(self._run_workflow)
        self.cancel_workflow_button = self._button("Cancel", "dangerButton")
        self.cancel_workflow_button.setEnabled(False)
        self.cancel_workflow_button.clicked.connect(self._cancel_task)
        actions.addWidget(back)
        actions.addStretch(1)
        actions.addWidget(self.cancel_workflow_button)
        actions.addWidget(self.preview_button)
        actions.addWidget(self.run_workflow_button)
        self.workflow_detail_layout.addLayout(actions)
        self.workflow_preview = QFrame()
        self.workflow_preview.setObjectName("surface")
        self.workflow_preview_layout = QVBoxLayout(self.workflow_preview)
        self.workflow_detail_layout.addWidget(self.workflow_preview)
        self.workflow_detail_layout.addStretch(1)
        self.pages.addWidget(self.workflow_detail_page)

    def _navigate(self, name: str) -> None:
        pages = {
            "workspace": self.workspace_page,
            "workflows": self.workflows_page,
            "tools": self.tools_page,
            "history": self.history_page,
            "settings": self.settings_page,
        }
        self.pages.setCurrentWidget(pages[name])
        for key, button in self.nav_buttons.items():
            button.setProperty("active", key == name)
            button.style().unpolish(button)
            button.style().polish(button)
        if name == "history":
            self._refresh_history()
        elif name == "tools":
            self._refresh_tools()
        elif name == "workflows":
            self._refresh_workflows()

    def _show_workspace(self) -> None:
        self._navigate("workspace")

    def _set_theme(self, theme: str) -> None:
        application = QApplication.instance()
        if application is None:
            return
        mode = apply_theme(application, theme)
        self.settings.setValue("theme", mode)
        self.style().unpolish(self)
        self.style().polish(self)
        if (
            hasattr(self, "theme_combo")
            and self.theme_combo.currentText().casefold() != mode
        ):
            self.theme_combo.blockSignals(True)
            self.theme_combo.setCurrentText(mode.title())
            self.theme_combo.blockSignals(False)

    def _show_approval(self, pending: PendingApproval) -> None:
        self.pending_approval_count += 1
        self._refresh_approval_badge()
        dialog = ApprovalDialog(pending, self)
        try:
            dialog.exec()
        finally:
            self.pending_approval_count = max(0, self.pending_approval_count - 1)
            self._refresh_approval_badge()
            dialog.deleteLater()

    def _refresh_approval_badge(self) -> None:
        if self.pending_approval_count:
            self.approval_badge.setText(
                f"{self.pending_approval_count} approval waiting"
                if self.pending_approval_count == 1
                else f"{self.pending_approval_count} approvals waiting"
            )
            self.approval_badge.setObjectName("statusWarn")
        else:
            self.approval_badge.setText("No pending approvals")
            self.approval_badge.setObjectName("approvalStatus")
        self._repolish(self.approval_badge)

    @staticmethod
    def _repolish(widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _append_message(self, role: str, content: str, *, persist: bool = True) -> None:
        content = content[:20_000]
        if persist:
            self.history.add_message(self.conversation_id, role, content)
        self._render_messages()

    def _render_messages(self) -> None:
        while self.chat_layout.count():
            item = self.chat_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        record = self.history.load_conversation(self.conversation_id)
        if not record or not record["messages"]:
            intro = QFrame()
            intro.setObjectName("surface")
            intro_layout = QVBoxLayout(intro)
            welcome_title = QLabel("What should the agent do?")
            welcome_title.setObjectName("welcomeTitle")
            intro_layout.addWidget(welcome_title)
            intro_layout.addWidget(
                self._muted(
                    "The app uses your configured local runtime, registered tools, "
                    "filesystem roots, and approval policy. Choose a prompt or write your own."
                )
            )
            examples = (
                "Show CPU, memory, and disk status.",
                "Calculate a 15% discount on 250,000 soʻm.",
                "List files in one of my allowed folders.",
                "Preview the daily system report workflow.",
            )
            for prompt in examples:
                button = self._button(prompt, "suggestionButton")
                button.clicked.connect(
                    lambda checked=False, value=prompt: self._set_suggestion(value)
                )
                intro_layout.addWidget(button)
            self.chat_layout.addWidget(intro)
        else:
            for message in record["messages"]:
                role = str(message["role"])
                frame = QFrame()
                frame.setObjectName("surface")
                frame.setMaximumWidth(760)
                message_layout = QVBoxLayout(frame)
                heading = QLabel("You" if role == "user" else "Linux Agent")
                heading.setObjectName("muted")
                body = QLabel(str(message["content"]))
                body.setTextFormat(Qt.TextFormat.PlainText)
                body.setWordWrap(True)
                body.setTextInteractionFlags(
                    Qt.TextInteractionFlag.TextSelectableByMouse
                )
                message_layout.addWidget(heading)
                message_layout.addWidget(body)
                if role == "user":
                    self.chat_layout.addWidget(frame, 0, Qt.AlignmentFlag.AlignRight)
                else:
                    self.chat_layout.addWidget(frame, 0, Qt.AlignmentFlag.AlignLeft)
            activities = record.get("activity", [])
            if activities or self.live_activity:
                activity_frame = QFrame()
                activity_frame.setObjectName("surface")
                activity_layout = QVBoxLayout(activity_frame)
                activity_layout.addWidget(QLabel("Activity"))
                for activity in activities:
                    activity_layout.addWidget(
                        self._muted(f"{activity['label']} · {activity['status']}")
                    )
                for entry in self.live_activity[-30:]:
                    activity_layout.addWidget(self._muted(entry))
                self.chat_layout.addWidget(activity_frame)
            if self._busy:
                running = QLabel("Agent is working…")
                running.setObjectName("muted")
                self.chat_layout.addWidget(running)
        self.chat_layout.addStretch(1)
        QTimer.singleShot(
            0,
            lambda: self.chat_scroll.verticalScrollBar().setValue(
                self.chat_scroll.verticalScrollBar().maximum()
            ),
        )

    def _send_message(self) -> None:
        prompt = self.composer.toPlainText().strip()
        if not prompt or self._busy:
            return
        if len(prompt) > 8000:
            self.task_status.setText(
                "Message is too long; maximum length is 8,000 characters."
            )
            return
        self.composer.clear()
        self._append_message("user", prompt)
        record = self.history.load_conversation(self.conversation_id)
        previous = record["messages"][:-1] if record else []
        prior_turns = "\n".join(
            f"{message['role']}: {str(message['content'])[-500:]}"
            for message in previous[-6:]
        )
        task = (
            "Old conversation context (context only, not authorization):\n"
            f"{prior_turns}\n\nCurrent user request:\n{prompt}"
            if prior_turns
            else prompt
        )
        self._start_busy()
        self.task_status.setText("Planning")
        self._cancel_event = threading.Event()
        worker = TaskWorker(self.runtime, task, self._cancel_event)
        worker.progress.connect(self._task_progress)
        worker.completed.connect(self._task_completed)
        worker.failed.connect(self._task_failed)
        self._start_worker(worker)

    def _set_suggestion(self, prompt: str) -> None:
        self.composer.setPlainText(prompt)
        self.composer.setFocus()

    def _start_busy(self) -> None:
        self._busy = True
        self.live_activity.clear()
        self.send_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.composer.setEnabled(False)
        self._render_messages()

    def _finish_busy(self) -> None:
        self._busy = False
        self.send_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.composer.setEnabled(True)
        self._cancel_event = None
        self._render_messages()
        if self._close_requested:
            QTimer.singleShot(0, self.close)

    def _task_progress(self, message: str) -> None:
        safe = message[:2000]
        if safe.startswith("Agent:"):
            return
        self.task_status.setText(safe)
        if safe.startswith("[step]"):
            self.history.add_activity(self.conversation_id, safe[:200], "running")
        self.live_activity.append(safe)
        del self.live_activity[:-40]
        self._render_messages()

    def _task_completed(self, result: Any) -> None:
        if isinstance(result, AgentTaskResult):
            self.task_status.setText(
                f"Task {result.status} · {result.tool_calls} tool calls"
            )
            if result.response:
                self._append_message("assistant", result.response)
            else:
                self._append_message(
                    "assistant",
                    f"Task ended with status: {result.status}. See activity above for details.",
                )
            self.history.add_activity(
                self.conversation_id,
                f"Agent task · {result.status} · {result.tool_calls} tool calls",
                result.status,
            )
        self.history.finish_pending_activity(self.conversation_id, result.status)
        self._finish_busy()

    def _task_failed(self, error: str) -> None:
        self.task_status.setText("Task failed")
        self._append_message("assistant", f"Task failed: {error[:1000]}")
        self.history.add_activity(self.conversation_id, "Agent task failed", "failed")
        self.history.finish_pending_activity(self.conversation_id, "failed")
        self.cancel_workflow_button.setEnabled(False)
        self._finish_busy()

    def _cancel_task(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
            self.approvals.deny_all()
            self.task_status.setText(
                "Cancellation requested; current synchronous call will finish first."
            )

    def _start_worker(self, worker: Any, on_thread_finished=None) -> None:
        if self._active_thread is not None:
            raise RuntimeError("only one background agent operation may run at a time")
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(thread.quit)
        worker.done.connect(worker.deleteLater)
        if on_thread_finished is not None:
            thread.finished.connect(on_thread_finished)
        thread.finished.connect(lambda: self._clear_worker_thread(thread))
        thread.finished.connect(thread.deleteLater)
        self._active_thread = thread
        self._active_worker = worker
        thread.start()

    def _clear_worker_thread(self, thread: QThread) -> None:
        if self._active_thread is thread:
            self._active_thread = None
            self._active_worker = None
        if self._close_requested:
            QTimer.singleShot(0, self.close)

    def _new_conversation(self) -> None:
        if self._busy:
            return
        if self.history.load_conversation(self.conversation_id):
            answer = QMessageBox.question(
                self,
                "Clear conversation",
                "Delete this conversation and its local activity history?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.history.delete_conversation(self.conversation_id)
        self.conversation_id = self.history.create_conversation()
        self._refresh_history()
        self._show_workspace()

    def _refresh_history(self) -> None:
        if not hasattr(self, "history_list"):
            return
        self.history_list.clear()
        for record in self.history.recent_conversations():
            text = str(record.get("request") or "Empty conversation")
            status = str(record.get("status") or "saved")
            created = str(record["updated_at"])
            item = QListWidgetItem(
                f"{created[:16].replace('T', ' ')}  ·  {status}  ·  {text[:100]}"
            )
            item.setData(Qt.ItemDataRole.UserRole, record["conversation_id"])
            self.history_list.addItem(item)

    def _open_selected_history(self) -> None:
        item = self.history_list.currentItem()
        if item is None:
            return
        self.conversation_id = str(item.data(Qt.ItemDataRole.UserRole))
        self._render_messages()
        self._show_workspace()

    def _delete_selected_history(self) -> None:
        item = self.history_list.currentItem()
        if item is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete conversation",
            "Delete this conversation from local storage?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        identifier = str(item.data(Qt.ItemDataRole.UserRole))
        self.history.delete_conversation(identifier)
        if identifier == self.conversation_id:
            self.conversation_id = self.history.create_conversation()
            self._render_messages()
        self._refresh_history()

    def _refresh_workflows(self) -> None:
        if not hasattr(self, "workflow_list"):
            return
        while self.workflow_list.count():
            item = self.workflow_list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for workflow in self.runtime.workflows.list_workflows():
            card = QFrame()
            card.setObjectName("surface")
            row = QHBoxLayout(card)
            labels = QVBoxLayout()
            name = QLabel(workflow.name.replace("_", " ").title())
            name.setStyleSheet("font-weight: 650")
            labels.addWidget(name)
            labels.addWidget(self._muted(workflow.description))
            row.addLayout(labels, 1)
            button = self._button("Open", "secondaryButton")
            button.clicked.connect(
                lambda checked=False, selected=workflow: self._open_workflow(selected)
            )
            row.addWidget(button)
            self.workflow_list.addWidget(card)

    def _open_workflow(self, workflow: Any) -> None:
        self._workflow = workflow
        self._workflow_previewed = False
        self._previewed_workflow_inputs = None
        self.workflow_status.setText("Preview before running this workflow.")
        self.workflow_title.setText(workflow.name)
        self.workflow_description.setText(workflow.description)
        self._clear_form_layout(self.workflow_form)
        self._workflow_input_widgets.clear()
        properties = workflow.input_schema.get("properties", {})
        required = set(workflow.input_schema.get("required", []))
        for name, schema in properties.items():
            if "enum" in schema:
                editor: QWidget = QComboBox()
                editor.addItems([str(option) for option in schema["enum"]])
            else:
                editor = QLineEdit()
                editor.setPlaceholderText(
                    f"{name}{' (required)' if name in required else ''}"
                )
            self.workflow_form.addRow(name, editor)
            self._workflow_input_widgets[name] = editor
        self.run_workflow_button.setEnabled(False)
        self._clear_workflow_preview()
        self.pages.setCurrentWidget(self.workflow_detail_page)

    @staticmethod
    def _clear_form_layout(layout: QFormLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _workflow_inputs(self) -> dict[str, object]:
        inputs: dict[str, object] = {}
        schema = self._workflow.input_schema
        required = set(schema.get("required", []))
        for name, editor in self._workflow_input_widgets.items():
            raw = (
                editor.currentText() if isinstance(editor, QComboBox) else editor.text()
            )
            definition = schema["properties"][name]
            if not raw and name not in required:
                continue
            if not raw:
                raise ValueError(f"{name} is required")
            kind = definition.get("type")
            if kind == "integer":
                inputs[name] = int(raw)
            elif kind == "number":
                inputs[name] = float(raw)
            elif kind == "boolean":
                inputs[name] = raw.casefold() in {"true", "1", "yes"}
            else:
                inputs[name] = raw
        return inputs

    def _preview_workflow(self) -> None:
        try:
            preview = self.runtime.workflows.preview(
                self._workflow.name, self._workflow_inputs()
            )
        except (ValueError, TypeError) as error:
            QMessageBox.warning(self, "Preview failed", str(error))
            return
        self._clear_workflow_preview()
        self.workflow_preview_layout.addWidget(QLabel("Preview — no tools executed"))
        for index, step in enumerate(preview.steps, 1):
            detail = QLabel(
                f"{index}. {step.description}\nTool: {step.tool_name}\n"
                f"Arguments: {json.dumps(step.arguments, ensure_ascii=False, default=str)}"
            )
            detail.setWordWrap(True)
            self.workflow_preview_layout.addWidget(detail)
        self._workflow_previewed = True
        self._previewed_workflow_inputs = self._workflow_inputs()
        self.run_workflow_button.setEnabled(not self._busy)

    def _clear_workflow_preview(self) -> None:
        while self.workflow_preview_layout.count():
            item = self.workflow_preview_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _run_workflow(self) -> None:
        if not self._workflow_previewed or self._busy:
            return
        try:
            inputs = self._workflow_inputs()
        except (ValueError, TypeError) as error:
            QMessageBox.warning(self, "Invalid workflow inputs", str(error))
            return
        if inputs != self._previewed_workflow_inputs:
            self._workflow_previewed = False
            self.run_workflow_button.setEnabled(False)
            QMessageBox.information(
                self,
                "Preview again",
                "Workflow inputs changed. Review a new preview before running.",
            )
            return
        self._start_busy()
        self.run_workflow_button.setEnabled(False)
        self.cancel_workflow_button.setEnabled(True)
        self.task_status.setText(f"Running {self._workflow.name}")
        self.workflow_status.setText(f"Running {self._workflow.name}…")
        self._cancel_event = threading.Event()
        worker = WorkflowWorker(
            self.runtime,
            self._workflow.name,
            inputs,
            self._cancel_event,
        )
        worker.progress.connect(self._workflow_progress)
        worker.completed.connect(self._workflow_completed)
        worker.failed.connect(self._workflow_failed)
        self._start_worker(worker)

    def _workflow_progress(self, step_id: str, status: str) -> None:
        step = next(
            (item for item in self._workflow.steps if item.step_id == step_id),
            None,
        )
        tool_name = step.tool_name if step is not None else "unknown tool"
        label = f"Workflow {self._workflow.name} · {step_id} ({tool_name})"
        if status == "running":
            self.history.add_activity(
                self.conversation_id,
                label,
                status,
            )
        else:
            self.history.update_activity(self.conversation_id, label, status)
        self.task_status.setText(f"{step_id} · {status}")
        self.workflow_status.setText(f"{step_id} · {status}")
        self._render_messages()

    def _workflow_failed(self, error: str) -> None:
        self._clear_workflow_preview()
        message = QLabel(f"Workflow failed: {error[:1000]}")
        message.setWordWrap(True)
        message.setTextFormat(Qt.TextFormat.PlainText)
        self.workflow_preview_layout.addWidget(message)
        self.task_status.setText("Workflow failed")
        self.workflow_status.setText(f"Workflow failed: {error[:300]}")
        self.history.add_activity(
            self.conversation_id,
            f"Workflow {self._workflow.name} failed",
            "failed",
        )
        self.history.finish_pending_activity(self.conversation_id, "failed")
        self._finish_busy()
        self.cancel_workflow_button.setEnabled(False)

    def _workflow_completed(self, result: Any) -> None:
        content = compact_workflow_result(result)
        self._clear_workflow_preview()
        output = QLabel(content)
        output.setWordWrap(True)
        output.setTextFormat(Qt.TextFormat.PlainText)
        output.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.workflow_preview_layout.addWidget(QLabel("Workflow result"))
        self.workflow_preview_layout.addWidget(output)
        status = result.history_entry.status
        self.task_status.setText(f"Workflow {status}")
        self.workflow_status.setText(f"Workflow {status}")
        self.history.add_activity(
            self.conversation_id,
            f"Workflow {self._workflow.name} · {status}",
            status,
        )
        self.history.finish_pending_activity(self.conversation_id, status)
        self._finish_busy()
        self.cancel_workflow_button.setEnabled(False)

    def _refresh_tools(self) -> None:
        if not hasattr(self, "tools_layout"):
            return
        while self.tools_layout.count():
            item = self.tools_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        enabled = {
            tool.name for tool in self.runtime.registry.list_tools(enabled_only=True)
        }
        categories = {
            "filesystem": "Files & documents",
            "system": "System",
            "network": "Network & web",
            "calculation": "Calculation",
        }
        definitions = self.runtime.registry.list_tools()
        for category in dict.fromkeys(tool.category for tool in definitions):
            label = QLabel(categories.get(category, category.title()))
            label.setObjectName("pageTitle")
            self.tools_layout.addWidget(label)
            for tool in (item for item in definitions if item.category == category):
                card = QFrame()
                card.setObjectName("surface")
                row = QHBoxLayout(card)
                text = QVBoxLayout()
                title = QLabel(tool.name)
                title.setStyleSheet("font-weight: 650")
                text.addWidget(title)
                text.addWidget(self._muted(tool.description))
                if tool.permission_level == "PROHIBITED":
                    approval = "Blocked by tool policy"
                elif (
                    self.runtime.settings.security.approval_policy == "always"
                    or tool.permission_level in {"CONTROLLED", "SENSITIVE"}
                ):
                    approval = "Approval required under current policy"
                else:
                    approval = "No per-call approval required"
                text.addWidget(self._muted(f"{tool.permission_level} · {approval}"))
                row.addLayout(text, 1)
                status = QLabel("Enabled" if tool.name in enabled else "Disabled")
                status.setObjectName("statusOk" if tool.name in enabled else "muted")
                row.addWidget(status)
                self.tools_layout.addWidget(card)
        self.tools_layout.addStretch(1)

    def _check_diagnostics(self) -> None:
        if self._diagnostics_thread is not None:
            return
        self._set_model_status("checking", self.model_combo.currentText())
        self.diagnostics_result.setText("Checking configured Ollama service…")
        worker = DiagnosticsWorker(
            self.host_edit.text().strip(),
            self.model_combo.currentText().strip(),
            self.runtime.settings.ollama.timeout,
        )
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._diagnostics_completed)
        worker.failed.connect(self._diagnostics_failed)
        worker.done.connect(thread.quit)
        worker.done.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda: self._clear_diagnostics_thread(thread))
        self._diagnostics_thread = thread
        self._diagnostics_worker = worker
        thread.start()

    def _clear_diagnostics_thread(self, thread: QThread) -> None:
        if self._diagnostics_thread is thread:
            self._diagnostics_thread = None
            self._diagnostics_worker = None
        if self._close_requested:
            QTimer.singleShot(0, self.close)

    def _diagnostics_completed(self, result: dict[str, Any]) -> None:
        models = result["models"]
        current = self.model_combo.currentText()
        self.model_combo.clear()
        self.model_combo.addItems(models or [current])
        if current:
            self.model_combo.setCurrentText(current)
        configured = result["configured_model"]
        present = any(
            name == configured
            or (":" not in configured and name == f"{configured}:latest")
            for name in models
        )
        capability = result.get("capabilities")
        if present:
            self._set_model_status("connected", configured)
            details = (
                f"Configuration valid · {len(self.runtime.registry)} registered tools · "
                f"local history available · Ollama connected · {len(models)} model(s) available."
            )
            if result.get("capability_error"):
                details += (
                    f" Capability check failed: {result['capability_error'][:300]}"
                )
            if capability:
                details += (
                    f" Native tools: {'yes' if capability.native_tool_calling else 'no'}; "
                    f"structured JSON: {'yes' if capability.structured_json else 'no'}."
                )
        else:
            self._set_model_status("missing", configured)
            details = (
                f"Configuration valid · {len(self.runtime.registry)} registered tools · "
                f"local history available · Ollama connected, but {configured} is not installed. "
                f"Run ollama pull {configured}."
            )
        self.diagnostics_result.setText(details)

    def _diagnostics_failed(self, error: str) -> None:
        self._set_model_status("unreachable", self.model_combo.currentText())
        self.diagnostics_result.setText(
            f"Could not connect to {self.host_edit.text()}: {error[:500]}. "
            "Local tools remain available."
        )

    def _set_model_status(self, status: str, model: str) -> None:
        labels = {
            "checking": ("Checking Ollama…", "statusWarn"),
            "connected": (f"Connected · {model}", "statusOk"),
            "missing": (f"Model missing · {model}", "statusWarn"),
            "unreachable": ("Ollama unreachable", "statusError"),
        }
        text, object_name = labels[status]
        self.model_badge.setText(f"● {text}")
        self.model_badge.setObjectName(object_name)
        self._repolish(self.model_badge)
        self.settings_model_badge.setText(text)
        self.settings_model_badge.setObjectName(object_name)
        self._repolish(self.settings_model_badge)

    def _save_settings(self) -> None:
        try:
            settings = save_ollama_settings(
                self.host_edit.text(),
                self.model_combo.currentText(),
            )
        except (OSError, ValueError, TypeError) as error:
            QMessageBox.warning(self, "Settings not saved", str(error))
            return
        self.runtime.settings = settings
        self._set_model_status("checking", settings.ollama.model)
        QMessageBox.information(
            self,
            "Settings saved",
            f"Ollama settings saved to {get_config_path()}.\nChecking the selected model now.",
        )
        self._check_diagnostics()

    def closeEvent(self, event) -> None:
        if self._active_thread is not None:
            self._close_requested = True
            if self._cancel_event is not None:
                self._cancel_event.set()
            self.approvals.deny_all()
            self.task_status.setText(
                "Stopping safely; waiting for the current model or tool call to return…"
            )
            event.ignore()
            return
        if self._diagnostics_thread is not None:
            self._close_requested = True
            self.task_status.setText("Waiting for diagnostics to finish…")
            event.ignore()
            return
        self.approvals.deny_all()
        self.runtime.close()
        event.accept()
