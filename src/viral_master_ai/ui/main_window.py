"""Functional desktop dashboard."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable

import psutil
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMainWindow,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from viral_master_ai.database import connect, create_project
from viral_master_ai.projects import list_projects


class TaskSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class DatabaseTask(QRunnable):
    def __init__(self, operation: Callable[[], object]) -> None:
        super().__init__()
        self.operation = operation
        self.signals = TaskSignals()
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            self.signals.finished.emit(self.operation())
        except Exception as error:
            self.signals.failed.emit(str(error))


class MainWindow(QMainWindow):
    def __init__(self, database_path: Path) -> None:
        super().__init__()
        self.database_path = database_path
        self._tasks: list[DatabaseTask] = []
        self.setWindowTitle("VIRAL MASTER AI")
        self.resize(1120, 720)
        self.setMinimumSize(860, 560)
        self.setStyleSheet("""
            QMainWindow,QWidget { background:#08111f; color:#e7f0ff; font-family:'Segoe UI'; }
            QLabel#title { font-size:25px; font-weight:700; color:#e8f4ff; }
            QLabel#subtitle { color:#91a9c7; font-size:12px; }
            QPushButton { background:#12314a; color:#e9f7ff; border:1px solid #286080;
                border-radius:8px; padding:9px 14px; }
            QPushButton#primary { background:#087e9b; border-color:#22c5df; font-weight:600; }
            QTableWidget { background:#0c1929; alternate-background-color:#102238;
                border:1px solid #203b59; gridline-color:#20334b; }
            QHeaderView::section { background:#142941; color:#9edcf0; padding:8px; border:0; }
        """)
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("VIRAL MASTER AI")
        title.setObjectName("title")
        subtitle = QLabel("CENTRAL DE PRODUÇÃO  /  AMBIENTE LOCAL")
        subtitle.setObjectName("subtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch()
        self.refresh_button = QPushButton("Atualizar painel")
        self.refresh_button.clicked.connect(self.refresh)
        header.addWidget(self.refresh_button)
        layout.addLayout(header)

        metrics = QHBoxLayout()
        self.cpu = self._metric("CPU  —")
        self.ram = self._metric("MEMÓRIA  —")
        self.project_count = self._metric("PROJETOS  —")
        for widget in (self.cpu, self.ram, self.project_count):
            metrics.addWidget(widget)
        layout.addLayout(metrics)

        section = QHBoxLayout()
        section.addWidget(QLabel("SEUS PROJETOS"))
        section.addStretch()
        self.add_button = QPushButton("＋ Novo projeto")
        self.add_button.setObjectName("primary")
        self.add_button.clicked.connect(self.create_project_dialog)
        section.addWidget(self.add_button)
        layout.addLayout(section)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["ID", "Nome", "Status", "Atualizado em"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)
        self.status = QLabel("Conectando ao banco local…")
        self.status.setObjectName("subtitle")
        layout.addWidget(self.status)
        self.setCentralWidget(root)

        psutil.cpu_percent(interval=None)
        self.telemetry = QTimer(self)
        self.telemetry.timeout.connect(self.refresh_telemetry)
        self.telemetry.start(2000)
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

    def _run_db(self, operation: Callable[[], object], success: Callable[[object], None]) -> None:
        task = DatabaseTask(operation)
        self._tasks.append(task)

        def done(value: object) -> None:
            if task in self._tasks:
                self._tasks.remove(task)
            success(value)

        def failed(message: str) -> None:
            if task in self._tasks:
                self._tasks.remove(task)
            self.status.setText(f"Falha no banco local: {message}")
            self.refresh_button.setEnabled(True)
            self.add_button.setEnabled(True)
            QMessageBox.warning(self, "Erro no banco de dados", message)

        task.signals.finished.connect(done)
        task.signals.failed.connect(failed)
        QThreadPool.globalInstance().start(task)

    def refresh_telemetry(self) -> None:
        self.cpu.setText(f"CPU  {psutil.cpu_percent(interval=None):.0f}%")
        self.ram.setText(f"MEMÓRIA  {psutil.virtual_memory().percent:.0f}%")

    def refresh(self) -> None:
        self.refresh_button.setEnabled(False)
        self.status.setText("Carregando projetos…")

        def load() -> list[dict[str, object]]:
            with connect(self.database_path) as connection:
                return list_projects(connection)

        def display(value: object) -> None:
            rows = value if isinstance(value, list) else []
            self.project_count.setText(f"PROJETOS  {len(rows)}")
            self.table.setRowCount(len(rows))
            for row, project in enumerate(rows):
                values = (project["id"], project["name"], project["status"], project["updated_at"])
                for column, item in enumerate(values):
                    self.table.setItem(row, column, QTableWidgetItem(str(item)))
            self.status.setText(f"Banco local conectado  •  {len(rows)} projeto(s)")
            self.refresh_button.setEnabled(True)

        self._run_db(load, display)

    def create_project_dialog(self) -> None:
        name, accepted = QInputDialog.getText(self, "Novo projeto", "Nome do projeto:")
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
            self.status.setText(f"Projeto “{name.strip()}” criado.")
            self.refresh()

        self._run_db(save, saved)
