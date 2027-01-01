"""Launch the VIRAL MASTER AI desktop application."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from viral_master_ai.bootstrap import initialize
from viral_master_ai.ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("VIRAL MASTER AI")
    try:
        state = initialize()
        window = MainWindow(state["database"])
    except Exception as error:
        QMessageBox.critical(
            None,
            "Falha ao iniciar o VIRAL MASTER AI",
            f"Não foi possível preparar o ambiente local.\n\n{error}",
        )
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
