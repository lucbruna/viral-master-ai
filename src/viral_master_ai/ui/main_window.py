"""Functional desktop control center."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import psutil
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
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
QLabel.metric { background: #101f33; border: 1px solid #203b59; border-radius: 10px; padding: 14px; color: #7de7ff; font-size: 16px; }
QPushButton { background: #12314a; color: #e9f7ff; border: 1px solid #286080; border-radius: 8px; padding: 9px 14px; }
QPushButton:hover { background: #174663; }
QPushButton#primary { background: #087e9b; border-color: #22c5df; font-weight: 600; }
QTableWidget { background: #0c1929; alternate-background-color: #102238; border: 1px solid #203b59; border-radius: 8px; gridline-color: #20334b; }
QHeaderView::section { background: #142941; color: #9edcf0; padding: 8px; border: 0; }
"""


class MainWindow(QMainWindow):
    """Desktop shell with live system metrics and SQLite project list."""

    def __init__(self, database_path: Path) -> None:
        super().__init__()
        self.database_path = database_path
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
        self.project_metric = self._metric("PROJETOS  0")
        metrics.addWidget(self.cpu_metric)
        metrics.addWidget(self.ram_metric)
        metrics.addWidget(self.project_metric)
        layout.addLayout(metrics)

        section = QHBoxLayout()
        section_title = QLabel("SEUS PROJETOS")
        section_title.setStyleSheet("font-size: 16px; font-weight: 600;")
        section.addWidget(section_title)
        section.addStretch()
        add_button = QPushButton("＋ Novo projeto")
        add_button.setObjectName("primary")
        add_button.clicked.connect(self.create_project_dialog)
        section.addWidget(add_button)
        layout.addLayout(section)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["ID", "Nome", "Status", "Atualizado em"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(1, self.table.horizontalHeader().ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("Sistema pronto. Os dados ficam armazenados localmente.")
        self.status_label.setObjectName("subtitle")
        layout.addWidget(self.status_label)
        self.setCentralWidget(root)
        self.refresh()

    @staticmethod
    def _metric(text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("class", "metric")
        label.setMinimumHeight(58)
        label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        label.setStyleSheet(
            "background:#101f33;border:1px solid #203b59;border-radius:10px;"
            "padding:14px;color:#7de7ff;font-size:15px;"
        )
        return label

    def refresh(self) -> None:
        """Refresh system telemetry and the persisted project list."""
        cpu = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory().percent
        self.cpu_metric.setText(f"CPU  {cpu:.0f}%")
        self.ram_metric.setText(f"MEMÓRIA  {ram:.0f}%")

        with connect(self.database_path) as connection:
            projects = list_projects(connection)
        self.project_metric.setText(f"PROJETOS  {len(projects)}")
        self.table.setRowCount(len(projects))
        for row_index, project in enumerate(projects):
            values = (
                str(project["id"]),
                project["name"],
                project["status"],
                project["updated_at"],
            )
            for column, value in enumerate(values):
                self.table.setItem(row_index, column, QTableWidgetItem(value))
        self.status_label.setText(
            f"Banco local conectado  •  {len(projects)} projeto(s) carregado(s)"
        )

    def create_project_dialog(self) -> None:
        """Ask for a project name and persist it in SQLite."""
        name, accepted = QInputDialog.getText(
            self, "Novo projeto", "Nome do projeto:"
        )
        if not accepted:
            return
        try:
            with connect(self.database_path) as connection:
                create_project(connection, name)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Não foi possível criar", str(error))
            return
        self.refresh()
        self.status_label.setText(f"Projeto “{name.strip()}” criado com sucesso.")
