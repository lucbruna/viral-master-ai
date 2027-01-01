"""Functional desktop control center with non-blocking data access."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable

import psutil
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from viral_master_ai.database import connect, create_project
from viral_master_ai.projects import list_projects


STYLESHEET = """
QMainWindow, QWidget { background: #08111f; color: #e7f0ff; font-family: 'Segoe UI'; }
QLabel#title { font-size: 25px; font-weight: 700; color: #e8f4ff; }
QLabel#subtitle { color: #91a9c7; font-size: 12px; }
QPushButton { background: #12314a; color: #e9f7ff; border: 1px solid #286080; border-radius: 8px; padding: 9px 14px; }
QPushButton:hover { background: #174663; }
QPushButton#primary { background: #087e9b; border-color: #22c5df; font-weight: 600; }
QTableWidget { background: #0c1929; alternate-background-color: #102238; border: 1px solid #203b59; border-radius: 8px; gridline-color: #20334b; }
QHeaderView::section { background: #142941; color: #9edcf0; padding: 8px; border: 0; }
"""


class _TaskSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class _DatabaseTask(QRunnable):
    """Run a database operation outside the Qt GUI thread."""

    def __init__(self, operation: Callable[[], object]) -> None:
        super().__init__()
        self.operation = operation
        self.signals = _TaskSignals()

    def run(self) -> None:
        try:
            self.signals.finished.emit(self.operation())
        except (sqlite3.Error, OSError, ValueError) as error:
            self.signals.failed.emit(str(error))


class MainWindow(QMainWindow):
    """Desktop shell with live system metrics and SQLite project list."""

    def __init__(self, database_path: Path) -> None:
        super().__init__()
        self.database_path = database_path
        self.thread_pool = QThreadPool.globalInstance()
        self._active_tasks: list[_DatabaseTask] = []
        self.setWindowTitle("VIRAL MASTER AI")
        self.resize(1120, 720)
        self.setMinimumSize(860, 560)
        self.setStyleSheet(STYLESHEET)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        header = QHBoxLayout()
        title_block = QVBoxLayout()
        title = QLabel("VIRAL MASTER AI")
        title.setObjectName("title")
        subtitle = QLabel("CENTRAL DE PRODUÇÃO  /  AMBIENTE LOCAL")
        subtitle.setObjectName("subtitle")
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        header.addLayout(title_block)
        header.addStretch()
        self.refresh_button = QPushButton("Atualizar painel")
        self.refresh_button.clicked.connect(self.refresh)
        header.addWidget(self.refresh_button)
        layout.addLayout(header)

        metrics = QHBoxLayout()
        self.cpu_metric = self._metric("CPU  —")
        self.ram_metric = self._metric("MEMÓRIA  —")
        self.project_metric = self._metric("PROJETOS  —")
        metrics.addWidget(self.cpu_metric)
        metrics.addWidget(self.ram_metric)
        metrics.addWidget(self.project_metric)
        layout.addLayout(metrics)

        section = QHBoxLayout()
        section_title = QLabel("SEUS PROJETOS")
        section_title.setStyleSheet("font-size: 16px; font-weight: 600;")
        section.addWidget(section_title)
        section.addStretch()
        self.add_button = QPushButton("＋ Novo projeto")
        self.add_button.setObjectName("primary")
        self.add_button.clicked.connect(self.create_project_dialog)
        section.addWidget(self.add_button)
        layout.addLayout(section)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["ID", "Nome", "Status", "Atualizado em"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("Inicializando conexão com o banco local…")
        self.status_label.setObjectName("subtitle")
        layout.addWidget(self.status_label)
        self.setCentralWidget(root)

        # interval=None returns the latest CPU delta without sleeping.
        psutil.cpu_percent(interval=None)
        self.telemetry_timer = QTimer(self)
        self.telemetry_timer.timeout.connect(self.refresh_telemetry)
        self.telemetry_timer.start(2000)
        self.refresh_telemetry()
        self.refresh()

    @staticmethod
    def _metric(text: str) -> QLabel:
        label = QLabel(text)
        label.setMinimumHeight(58)
        label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        label.setStyleSheet(
            "background:#101f33;border:1px solid #203b59;border-radius:10px;"
            "padding:14px;color:#7de7ff;font-size:15px;"
        )
        return label

    def _start_task(
        self, operation: Callable[[], object], on_success: Callable[[object], None]
    ) -> None:
        task = _DatabaseTask(operation)
        self._active_tasks.append(task)

        def completed(result: object) -> None:
            if task in self._active_tasks:
                self._active_tasks.remove(task)
            on_success(result)

        def failed(message: str) -> None:
            if task in self._active_tasks:
                self._active_tasks.remove(task)
            self.status_label.setText(f"Falha no banco local: {message}")
            QMessageBox.warning(self, "Erro no banco de dados", message)

        task.signals.finished.connect(completed)
        task.signals.failed.connect(failed)
        self.thread_pool.start(task)

    def refresh_telemetry(self) -> None:
        """Update CPU/RAM labels without blocking the GUI."""
        cpu = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory().percent
        self.cpu_metric.setText(f"CPU  {cpu:.0f}%")
        self.ram_metric.setText(f"MEMÓRIA  {ram:.0f}%")

    def refresh(self) -> None:
        """Load persisted projects on a worker thread."""
        self.refresh_button.setEnabled(False)
        self.status_label.setText("Carregando projetos…")

        def load() -> list[dict[str, object]]:
            with connect(self.database_path) as connection:
                return list_projects(connection)

        def show(projects: object) -> None:
            rows = projects if isinstance(projects, list) else []
            self.project_metric.setText(f"PROJETOS  {len(rows)}")
            self.table.setRowCount(len(rows))
            for row_index, project in enumerate(rows):
                values = (
                    str(project["id"]),
                    str(project["name"]),
                    str(project["status"]),
                    str(project["updated_at"]),
                )
                for column, value in enumerate(values):
                    self.table.setItem(row_index, column, QTableWidgetItem(value))
            self.status_label.setText(
                f"Banco local conectado  •  {len(rows)} projeto(s) carregado(s)"
            )
            self.refresh_button.setEnabled(True)

        self._start_task(load, show)

    def create_project_dialog(self) -> None:
        """Ask for a project name and persist it on a worker thread."""
        name, accepted = QInputDialog.getText(
            self, "Novo projeto", "Nome do projeto:"
        )
        if not accepted:
            return
        if not name.strip():
            QMessageBox.warning(self, "Nome inválido", "Informe um nome para o projeto.")
            return

        self.add_button.setEnabled(False)

        def save() -> int:
            with connect(self.database_path) as connection:
                return create_project(connection, name)

        def saved(_: object) -> None:
            self.add_button.setEnabled(True)
            self.status_label.setText(f"Projeto “{name.strip()}” criado com sucesso.")
            self.refresh()

        self._start_task(save, saved)
