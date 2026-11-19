"""Entrypoint for the Linux Agent Qt desktop application."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from interfaces.desktop.theme import apply_theme


def main() -> None:
    application = QApplication(sys.argv)
    apply_theme(
        application,
        str(QSettings("LinuxAgent", "LinuxAgent").value("theme", "light")),
    )
    application.setApplicationName("Linux Agent")
    application.setApplicationDisplayName("Linux Agent")
    application.setOrganizationName("Linux Agent")
    application.setDesktopFileName("linux-agent")
    application.setWindowIcon(
        QIcon(str(Path(__file__).parent / "resources" / "linux-agent.svg"))
    )
    try:
        from interfaces.desktop.main_window import MainWindow

        window = MainWindow()
    except Exception as error:  # noqa: BLE001 -- startup errors must be shown instead of a traceback.
        QMessageBox.critical(
            None,
            "Linux Agent could not start",
            f"{type(error).__name__}: {error}",
        )
        raise SystemExit(1) from None
    window.show()
    raise SystemExit(application.exec())


if __name__ == "__main__":
    main()
