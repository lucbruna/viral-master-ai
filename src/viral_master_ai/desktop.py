"""Launch the VIRAL MASTER AI desktop application."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from viral_master_ai.bootstrap import initialize
from viral_master_ai.ui.main_window import MainWindow


def main() -> int:
    state = initialize()
    app = QApplication(sys.argv)
    app.setApplicationName("VIRAL MASTER AI")
    window = MainWindow(state["database"])
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
