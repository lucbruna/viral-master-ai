"""Functional desktop dashboard."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable

import psutil
from PySide6.QtCore import QCoreApplication, QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMainWindow,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from viral_master_ai.database import connect, create_project
from viral_master_ai.projects import (
    delete_project,
    list_archived_projects,
    list_projects,
    restore_project,
    update_project,
)


class TaskSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class TaskCallbacks(QObject):
    """Deliver worker results to slots owned by the GUI thread."""

    def __init__(
        self,
        succeeded: Callable[[object], None],
        failed: Callable[[str], None],
    ) -> None:
        super().__init__()
        self._succeeded = succeeded
        self._failed = failed

    @Slot(object)
    def on_success(self, value: object) -> None:
        self._succeeded(value)

    @Slot(str)
    def on_failure(self, message: str) -> None:
        self._failed(message)


class DatabaseTask(QRunnable):
    def __init__(self, operation: Callable[[], object]) -> None:
        super().__init__()
        self.operation = operation
        self.signals = TaskSignals()
        self.callbacks: TaskCallbacks | None = None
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
        self._closing = False
        self._refresh_generation = 0
        self._project_page = 0
        self._page_size = 100
        self._show_archived = False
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
        self.edit_button = QPushButton("Editar")
        self.edit_button.setEnabled(False)
        self.edit_button.clicked.connect(self.edit_selected_project)
        section.addWidget(self.edit_button)
        self.archive_button = QPushButton("Arquivar")
        self.archive_button.setEnabled(False)
        self.archive_button.clicked.connect(self.archive_selected_project)
        section.addWidget(self.archive_button)
        self.archive_view_button = QPushButton("Ver arquivo")
        self.archive_view_button.setCheckable(True)
        self.archive_view_button.toggled.connect(self.set_archive_view)
        section.addWidget(self.archive_view_button)
        self.restore_button = QPushButton("Restaurar")
        self.restore_button.setEnabled(False)
        self.restore_button.setVisible(False)
        self.restore_button.clicked.connect(self.restore_selected_project)
        section.addWidget(self.restore_button)
        layout.addLayout(section)

        pager = QHBoxLayout()
        self.previous_button = QPushButton("← Anterior")
        self.previous_button.clicked.connect(self.previous_page)
        self.page_label = QLabel("Página 1")
        self.next_button = QPushButton("Próxima →")
        self.next_button.clicked.connect(self.next_page)
        pager.addWidget(self.previous_button)
        pager.addStretch()
        pager.addWidget(self.page_label)
        pager.addStretch()
        pager.addWidget(self.next_button)
        layout.addLayout(pager)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["ID", "Nome", "Status", "Atualizado em"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.itemSelectionChanged.connect(self.update_selection_actions)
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

    def _run_db(
        self,
        operation: Callable[[], object],
        success: Callable[[object], None],
        *,
        generation: int | None = None,
    ) -> None:
        task = DatabaseTask(operation)
        self._tasks.append(task)

        def done(value: object) -> None:
            if task in self._tasks:
                self._tasks.remove(task)
            if self._closing:
                return
            if generation is not None and generation != self._refresh_generation:
                return
            success(value)

        def failed(message: str) -> None:
            if task in self._tasks:
                self._tasks.remove(task)
            if self._closing:
                return
            if generation is not None and generation != self._refresh_generation:
                return
            self.status.setText(f"Falha no banco local: {message}")
            self.refresh_button.setEnabled(True)
            self.add_button.setEnabled(True)
            QMessageBox.warning(self, "Erro no banco de dados", message)

        callbacks = TaskCallbacks(done, failed)
        task.callbacks = callbacks
        task.signals.finished.connect(
            callbacks.on_success, Qt.ConnectionType.QueuedConnection
        )
        task.signals.failed.connect(
            callbacks.on_failure, Qt.ConnectionType.QueuedConnection
        )
        QThreadPool.globalInstance().start(task)

    def refresh_telemetry(self) -> None:
        self.cpu.setText(f"CPU  {psutil.cpu_percent(interval=None):.0f}%")
        self.ram.setText(f"MEMÓRIA  {psutil.virtual_memory().percent:.0f}%")

    def refresh(self) -> None:
        """Load one bounded page; ignore stale responses from older refreshes."""
        self._refresh_generation += 1
        generation = self._refresh_generation
        self.refresh_button.setEnabled(False)
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)
        self.status.setText("Carregando projetos…")
        offset = self._project_page * self._page_size

        def load() -> tuple[list[dict[str, object]], int]:
            with connect(self.database_path) as connection:
                listing = list_archived_projects if self._show_archived else list_projects
                rows = listing(connection, limit=self._page_size, offset=offset)
                condition = "IS NOT NULL" if self._show_archived else "IS NULL"
                total = connection.execute(
                    f"SELECT COUNT(*) FROM projects WHERE deleted_at {condition}"
                ).fetchone()[0]
                return rows, int(total)

        def display(value: object) -> None:
            rows, total = value if isinstance(value, tuple) else ([], 0)
            pages = max(1, (total + self._page_size - 1) // self._page_size)
            if self._project_page >= pages:
                self._project_page = pages - 1
                self.refresh()
                return
            self.project_count.setText(f"PROJETOS  {total}")
            self.table.setRowCount(len(rows))
            for row, project in enumerate(rows):
                values = (
                    project["id"], project["name"],
                    project["status"], project["updated_at"],
                )
                for column, item in enumerate(values):
                    self.table.setItem(row, column, QTableWidgetItem(str(item)))
            self.page_label.setText(
                f"Página {self._project_page + 1} de {pages}  •  {len(rows)} exibidos"
            )
            self.previous_button.setEnabled(self._project_page > 0)
            self.next_button.setEnabled(self._project_page + 1 < pages)
            mode = "arquivado(s)" if self._show_archived else "ativo(s)"
            self.status.setText(f"Banco local conectado  •  {total} projeto(s) {mode}")
            self.update_selection_actions()
            self.refresh_button.setEnabled(True)

        self._run_db(load, display, generation=generation)

    def previous_page(self) -> None:
        if self._project_page > 0:
            self._project_page -= 1
            self.refresh()

    def next_page(self) -> None:
        self._project_page += 1
        self.refresh()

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


    def selected_project_id(self) -> int | None:
        """Return the ID of the selected project row."""
        row = self.table.currentRow()
        if row < 0 or self.table.item(row, 0) is None:
            return None
        try:
            return int(self.table.item(row, 0).text())
        except ValueError:
            return None

    def update_selection_actions(self) -> None:
        selected = self.selected_project_id() is not None
        self.edit_button.setEnabled(selected and not self._show_archived)
        self.archive_button.setEnabled(selected and not self._show_archived)
        self.restore_button.setEnabled(selected and self._show_archived)

    def set_archive_view(self, enabled: bool) -> None:
        self._show_archived = enabled
        self._project_page = 0
        self.archive_view_button.setText("Ver projetos ativos" if enabled else "Ver arquivo")
        self.restore_button.setVisible(enabled)
        self.add_button.setVisible(not enabled)
        self.edit_button.setVisible(not enabled)
        self.archive_button.setVisible(not enabled)
        self.refresh()

    def edit_selected_project(self) -> None:
        project_id = self.selected_project_id()
        if project_id is None or self._show_archived:
            return
        current_name = self.table.item(self.table.currentRow(), 1).text()
        name, accepted = QInputDialog.getText(
            self, "Editar projeto", "Nome do projeto:", text=current_name
        )
        if not accepted:
            return
        if not name.strip():
            QMessageBox.warning(self, "Nome inválido", "Informe um nome para o projeto.")
            return

        def save() -> bool:
            with connect(self.database_path) as connection:
                return update_project(connection, project_id, name=name)

        def saved(changed: object) -> None:
            self.status.setText("Projeto atualizado." if changed else "Projeto não encontrado.")
            self.refresh()

        self._run_db(save, saved)

    def archive_selected_project(self) -> None:
        project_id = self.selected_project_id()
        if project_id is None or self._show_archived:
            return
        answer = QMessageBox.question(
            self, "Arquivar projeto",
            "O projeto será movido para o arquivo e poderá ser restaurado. Continuar?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        def archive() -> bool:
            with connect(self.database_path) as connection:
                return delete_project(connection, project_id)

        def archived(changed: object) -> None:
            self.status.setText("Projeto arquivado." if changed else "Projeto não encontrado.")
            self.refresh()

        self._run_db(archive, archived)

    def restore_selected_project(self) -> None:
        project_id = self.selected_project_id()
        if project_id is None or not self._show_archived:
            return

        def restore() -> bool:
            with connect(self.database_path) as connection:
                return restore_project(connection, project_id)

        def restored(changed: object) -> None:
            self.status.setText("Projeto restaurado." if changed else "Projeto não encontrado.")
            self.refresh()

        self._run_db(restore, restored)


    def closeEvent(self, event) -> None:
        """Drain database workers before Qt destroys their signal objects."""
        self._closing = True
        self.telemetry.stop()
        QThreadPool.globalInstance().waitForDone()
        QCoreApplication.processEvents()
        super().closeEvent(event)
