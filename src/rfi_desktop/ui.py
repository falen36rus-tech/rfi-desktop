"""Russian desktop workspace for evidence-based RFI review."""
from __future__ import annotations

import os
import hashlib
import re
import threading
from pathlib import Path

import fitz
from PySide6.QtCore import QObject, QSettings, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QFont, QFontDatabase, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox,
    QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QToolBar, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .models import HEADER_FIELDS, Candidate, DocumentRecord, DocumentState, Evidence, MaterialRow, Project
from . import workspace
from .material_fields import layout as header_layout, field_label, split_field, VERSION as MATERIAL_FIELDS_VERSION
from .widgets import PdfDropTree, PdfView


FIELD_LABELS = HEADER_FIELDS
ROW_COLUMNS = [
    ("reviewed", "Проверено"), ("material", "Материал"),
    ("quantity_detected", "Количество из документа"),
    ("unit", "Ед."), ("section", "Участок"), ("work_name", "Наименование работы"),
    ("diameter", "Диаметр"), ("coordinates_from", "Координаты от"), ("coordinates_to", "Координаты до"),
    ("document_id", "Документ-источник"), ("source_page", "Страница"),
]
STATUS_LABELS = {
    "new": "Новый", "queued":"В очереди", "processing": "Обрабатывается", "ready": "Извлечён",
    "partial": "Неполная обработка", "cancelled": "Отменён", "error": "Ошибка",
    "reviewed": "Сверен человеком",
}


class ExtractionWorker(QObject):
    progress = Signal(int, int, str)
    completed = Signal(object)
    failed = Signal(str)
    document_ready = Signal(object)
    document_started = Signal(str)

    def __init__(self, paths, cancel_event, force_ocr=False, document_id=None,document_ids=None):
        super().__init__()
        self.paths = paths
        self.cancel_event = cancel_event
        self.force_ocr = force_ocr
        self.document_id = document_id
        self.document_ids=document_ids or {}

    @Slot()
    def run(self):
        try:
            from .extraction import extract_document
            kwargs = dict(cancel_event=self.cancel_event,
                          progress=lambda done, total, message: self.progress.emit(done, total, message),
                          force_ocr=self.force_ocr)
            if self.document_id:
                extracted = extract_document(self.paths[0], document_id=self.document_id, **kwargs)
                result = Project(documents=[extracted.document], candidates=extracted.candidates, rows=extracted.rows)
            else:
                result=Project();offset=0
                from .ocr import LocalOCREngine
                engine=LocalOCREngine()
                counts=[]
                for path in self.paths:
                    try:
                        with fitz.open(path) as pdf:counts.append(len(pdf))
                    except Exception:counts.append(0)
                total=sum(counts)
                for index,(path,count) in enumerate(zip(self.paths,counts)):
                    if self.cancel_event.is_set():break
                    self.document_started.emit(path)
                    def report(done,_total,message,base=offset,n=index):
                        self.progress.emit(base+done,total,f'PDF {n+1}/{len(self.paths)} · {Path(path).name}: {message}')
                    extracted=extract_document(path,document_id=self.document_ids.get(path),cancel_event=self.cancel_event,ocr=engine,
                                               progress=report,force_ocr=self.force_ocr)
                    one=Project(documents=[extracted.document],candidates=extracted.candidates,rows=extracted.rows,
                                supplied_fields_initialized=True,material_fields_version=MATERIAL_FIELDS_VERSION)
                    result.documents.append(extracted.document)
                    result.document_states[extracted.document.id]=workspace.state_from(one)
                    self.document_ready.emit(one)
                    offset+=count
                    if extracted.cancelled:break
            self.completed.emit(result)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class SourceValidationWorker(QObject):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, project):
        super().__init__()
        self.project = project

    @Slot()
    def run(self):
        try:
            from .validation import validate_sources
            if self.project.document_states:
                issues=[]
                for doc in self.project.documents:
                    scoped=workspace.view(self.project,doc.id)
                    issues.extend(validate_sources(scoped,reset_reviews=True))
                    workspace.put(self.project,doc.id,scoped)
                self.completed.emit(issues)
            else:self.completed.emit(validate_sources(self.project, reset_reviews=True))
        except Exception as exc:
            self.failed.emit(str(exc))


class SourceProbeWorker(QObject):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, path, cancel_event):
        super().__init__()
        self.path = path
        self.cancel_event = cancel_event

    @Slot()
    def run(self):
        try:
            from .validation import local_source_path
            path = local_source_path(str(self.path)).resolve(strict=True)
            local_source_path(str(path))
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    if self.cancel_event.is_set():
                        self.completed.emit({"cancelled": True})
                        return
                    digest.update(chunk)
            with fitz.open(path) as pdf:
                if pdf.needs_pass:
                    raise ValueError("Выбранный PDF защищён паролем")
                count = len(pdf)
            self.completed.emit({"path": str(path), "sha256": digest.hexdigest(), "page_count": count})
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    local_server_status=Signal(str)
    model_status_result=Signal(object)
    def __init__(self, project: Project | None = None, parent=None):
        super().__init__(parent)
        # Qt's offscreen backend on Windows does not enumerate system fonts.
        # Native desktop runs use the regular system font database.
        if not QFontDatabase.families():
            fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
            for filename in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
                if (fonts / filename).is_file():
                    QFontDatabase.addApplicationFont(str(fonts / filename))
        self.project = project or Project()
        upgraded=workspace.upgrade(self.project)
        from .learning import CorrectionMemory
        self._memory = CorrectionMemory()
        self.project_path: Path | None = None
        self._dirty = upgraded
        self._loading = False
        self._thread = None
        self._worker = None
        self._cancel_event = None
        self._pending_paths = []
        self._import_queue=[]
        self._received_document_ids=set()
        self._expanded_document_id=''
        self._close_when_finished = False
        self._revalidate_after_thread = False
        self._relocating_document_id = ""
        self._reprocess_document_id = None
        self._current_document_id = self.project.active_document_id
        self._source_evidence = []
        self._source_issues = []
        self._selection_bbox = None
        self._active_candidate_index = None
        self._model_status_value={'state':'checking','text':'Проверка Ollama / Qwen…'}
        self._model_status_busy=False
        self._local_stage=False
        self._server_starting=False
        self._settings = QSettings("RFI Desktop", "RFI Desktop")
        from . import __version__
        self.setWindowTitle(f"RFI Desktop {__version__}")
        self.resize(1550, 960)
        self.setMinimumSize(1120, 700)
        self._build_ui()
        self._apply_style()
        geometry = self._settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        self.refresh_all()
        self._local_start_cancel=threading.Event()
        self.local_server_status.connect(lambda message:self.statusBar().showMessage(message,12000))
        self.model_status_result.connect(self._receive_model_status)
        self._model_status_timer=QTimer(self)
        self._model_status_timer.setInterval(3000)
        self._model_status_timer.timeout.connect(self._poll_model_status)
        self._model_status_timer.start()
        QTimer.singleShot(0,self._poll_model_status)
        QTimer.singleShot(300,self._start_local_server)

    def _poll_model_status(self):
        if self._model_status_busy or self._local_start_cancel.is_set():return
        from .cloud_config import load_settings
        try:settings=load_settings()
        except Exception:
            self._receive_model_status({'state':'unknown','text':'Не удалось прочитать настройки модели'});return
        if not settings.get('enabled') or settings.get('provider')!='ollama':
            from .model_status import read_status
            self._receive_model_status(read_status(settings));return
        self._model_status_busy=True
        def poll():
            try:
                from .model_status import read_status
                value=read_status(settings)
            except Exception:value={'state':'unknown','text':'Состояние Ollama / Qwen неизвестно'}
            if not self._local_start_cancel.is_set():
                try:self.model_status_result.emit(value)
                except RuntimeError:pass
        threading.Thread(target=poll,daemon=True).start()

    def _receive_model_status(self,value):
        self._model_status_busy=False
        self._model_status_value=value
        self._render_model_status()

    def _render_model_status(self):
        value=self._model_status_value;state=value.get('state','unknown');text=value['text']
        if state=='offline' and self._server_starting:text='Ollama запускается…';state='checking'
        elif state=='loaded' and self._local_stage:text=f'Qwen: анализ схемы · {value.get("device","CPU")}'
        elif state=='waiting' and self._local_stage:text='Ollama запущена · Qwen загружается / ожидает ответа'
        colors={'loaded':('#e4f5e9','#176537'),'waiting':('#e7f0ff','#23579c'),
                'offline':('#fde8e7','#a22920'),'missing':('#fde8e7','#a22920')}
        bg,fg=colors.get(state,('#fff1d5','#7c520e'))
        self.state_label.setText(text)
        self.state_label.setMinimumWidth(self.state_label.fontMetrics().horizontalAdvance(text)+32)
        self.state_label.setStyleSheet(f'background:{bg};color:{fg};border-radius:12px;padding:5px 12px;')
        self.state_label.setToolTip('Проверяется примерно каждые 3 секунды. Загруженная модель может ожидать запроса. Сверка реквизитов подтверждается отдельно галочкой в форме.')

    def _start_local_server(self):
        from .cloud_config import load_settings
        settings=load_settings()
        if not settings["enabled"] or settings.get("provider")!="ollama":return
        self._server_starting=True
        self._render_model_status()
        def check():
            try:
                from .ollama_local import ensure_server
                ensure_server(settings["model"],self._local_start_cancel)
                message="Локальная Qwen готова. Сервер Ollama запущен."
            except Exception as error:message=str(error)
            self._server_starting=False
            if not self._local_start_cancel.is_set():
                try:self.local_server_status.emit(message)
                except RuntimeError:pass
        threading.Thread(target=check,daemon=True).start()

    def _build_ui(self):
        toolbar = QToolBar("Проект", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(toolbar)
        self.add_action = QAction("Добавить PDF", self)
        self.add_action.setToolTip("Добавить один или несколько PDF, сохранив результаты остальных документов")
        self.add_action.setShortcut(QKeySequence("Ctrl+I"))
        self.add_action.triggered.connect(self.add_pdfs)
        self.open_action = QAction("Открыть проект", self)
        self.open_action.setVisible(False)
        self.open_action.triggered.connect(self.open_project)
        self.save_action = QAction("Сохранить проект", self)
        self.save_action.setVisible(False)
        self.save_action.triggered.connect(self.save_project)
        self.export_action = QAction("Экспорт Excel", self)
        self.export_action.setToolTip('Экспорт данных выбранного PDF')
        self.export_action.setShortcut(QKeySequence("Ctrl+E"))
        self.export_action.triggered.connect(self.export_excel)
        self.validate_action = QAction("Проверить данные", self)
        self.validate_action.setVisible(False)
        self.validate_action.triggered.connect(self.show_validation)
        toolbar.addAction(self.add_action)
        toolbar.addSeparator()
        toolbar.addAction(self.export_action)
        memory_action = QAction("Память исправлений",self)
        memory_action.triggered.connect(self.show_correction_memory)
        toolbar.addAction(memory_action)
        cloud_action=QAction('Анализ схем',self)
        cloud_action.triggered.connect(self.configure_cloud)
        toolbar.addAction(cloud_action)

        container = QWidget()
        main = QVBoxLayout(container)
        main.setContentsMargins(18, 12, 18, 10)
        main.setSpacing(10)
        heading = QHBoxLayout()
        title = QLabel("Рабочая область RFI")
        title.setObjectName("title")
        heading.addWidget(title)
        heading.addStretch()
        from . import __version__
        build_details = QVBoxLayout()
        build_details.setSpacing(4)
        self.build_info = QLabel(f"Автор сборки: Богдан Петрович · Версия: {__version__}")
        self.build_info.setObjectName("muted")
        self.build_info.setAlignment(Qt.AlignmentFlag.AlignRight)
        build_details.addWidget(self.build_info)
        self.state_label = QLabel()
        self.state_label.setObjectName("state")
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        build_details.addWidget(self.state_label, alignment=Qt.AlignmentFlag.AlignRight)
        heading.addLayout(build_details)
        main.addLayout(heading)
        description = QLabel("Сверьте значения с оригиналом. Распознавание создаёт кандидаты; отметку проверки ставит человек.")
        description.setObjectName("muted")
        description.setWordWrap(True)
        main.addWidget(description)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 4, 0)
        left_layout.addWidget(QLabel("ДОКУМЕНТЫ"))
        self.documents_tree = PdfDropTree()
        self.documents_tree.setHeaderHidden(True)
        self.documents_tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.documents_tree.remove_requested.connect(self.remove_document)
        self.documents_tree.currentItemChanged.connect(lambda *_: self._document_selected())
        self.documents_tree.setMinimumWidth(190)
        self.documents_tree.itemSelectionChanged.connect(self._document_selected)
        self.documents_tree.itemExpanded.connect(self._document_expanded)
        self.documents_tree.itemCollapsed.connect(self._document_collapsed)
        self.documents_tree.pdfs_dropped.connect(self.import_paths)
        left_layout.addWidget(self.documents_tree)
        self.document_status = QLabel("Добавьте PDF для начала работы")
        self.document_status.setWordWrap(True)
        left_layout.addWidget(self.document_status)
        self.confirm_document_button = QPushButton("Документ сверен вручную", self)
        self.confirm_document_button.setToolTip("Используйте после полной ручной сверки документа, в том числе страниц, не обработанных автоматически.")
        self.confirm_document_button.clicked.connect(self.confirm_document)
        self.confirm_document_button.hide()
        self.relocate_button = QPushButton("Найти исходный PDF…", self)
        self.relocate_button.clicked.connect(self.relocate_source)
        self.relocate_button.hide()
        self.force_ocr_button = QPushButton("Повторить OCR документа…")
        self.force_ocr_button.setToolTip("Принудительно распознать изображения всех страниц, даже при наличии текстового слоя PDF")
        self.force_ocr_button.clicked.connect(self.reprocess_with_ocr)
        left_layout.addWidget(self.force_ocr_button)
        self.remove_document_button = QPushButton("Убрать выбранные")
        self.remove_document_button.clicked.connect(self.remove_document)
        left_layout.addWidget(self.remove_document_button)
        splitter.addWidget(left)

        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(4, 0, 4, 0)
        viewer_tools = QHBoxLayout()
        back = QPushButton("‹")
        back.setFixedWidth(30)
        back.clicked.connect(lambda: self.viewer.set_page(self.viewer.page_number - 1))
        viewer_tools.addWidget(back)
        self.page_label = QLabel("Стр.")
        viewer_tools.addWidget(self.page_label)
        self.page_spin = QSpinBox()
        self.page_spin.setRange(1, 1)
        self.page_spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.page_spin.setKeyboardTracking(False)
        self.page_spin.setFixedWidth(65)
        self.page_spin.setAccessibleName("Номер страницы")
        self.page_spin.setToolTip("Введите номер страницы и нажмите Enter")
        self.page_spin.valueChanged.connect(lambda value: self.viewer.set_page(value))
        viewer_tools.addWidget(self.page_spin)
        self.page_total = QLabel("/ 0")
        viewer_tools.addWidget(self.page_total)
        forward = QPushButton("›")
        forward.setFixedWidth(30)
        forward.clicked.connect(lambda: self.viewer.set_page(self.viewer.page_number + 1))
        viewer_tools.addWidget(forward)
        self.zoom = QComboBox()
        self.zoom.addItems(["По размеру", *[f"{value}%" for value in range(100, 401, 10)]])
        self.zoom.currentTextChanged.connect(self._zoom_changed)
        viewer_tools.addWidget(self.zoom)
        rotate = QPushButton("90°")
        rotate.setToolTip("Повернуть только выбранную страницу на 90°; оригинал PDF не изменяется")
        rotate.setFixedWidth(42)
        rotate.clicked.connect(lambda: self.viewer.rotate())
        viewer_tools.addWidget(rotate)
        viewer_tools.addStretch()
        center_layout.addLayout(viewer_tools)
        self.viewer = PdfView()
        self.viewer.page_loaded.connect(self._page_loaded)
        self.viewer.zoom_changed.connect(self._sync_viewer_zoom)
        self.viewer.rotation_changed.connect(self._page_rotated)
        self.viewer.problem.connect(self._show_problem)
        self.viewer.region_selected.connect(self._region_selected)
        center_layout.addWidget(self.viewer, 1)
        search_bar = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Найти в тексте страниц…")
        self.search_edit.returnPressed.connect(self.search_pages)
        search_bar.addWidget(self.search_edit)
        search = QPushButton("Найти")
        search.clicked.connect(self.search_pages)
        search_bar.addWidget(search)
        page_text_button = QPushButton("Текст страницы")
        page_text_button.clicked.connect(self.show_page_text)
        search_bar.addWidget(page_text_button)
        center_layout.addLayout(search_bar)
        selection_bar = QHBoxLayout()
        self.region_button = QPushButton("Выделить источник")
        self.region_button.setCheckable(True)
        self.region_button.toggled.connect(self.viewer.set_selection_mode)
        selection_bar.addWidget(self.region_button)
        self.attach_button = QPushButton("Привязать к выбранному")
        self.attach_button.setEnabled(False)
        self.attach_button.clicked.connect(self.attach_source)
        selection_bar.addWidget(self.attach_button)
        center_layout.addLayout(selection_bar)
        self.page_info = QLabel("Оригинал документа", self)
        self.page_info.setWordWrap(True)
        self.page_info.setObjectName("muted")
        self.page_info.hide()
        splitter.addWidget(center)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(4, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.addTab(self._build_header_tab(), "Реквизиты")
        # Keep the legacy row editor detached for project compatibility. It is
        # not a tab or an accessible part of the working form; Excel retains rows.
        self._legacy_rows = self._build_rows_tab()
        self._legacy_rows.setParent(self)
        self._legacy_rows.hide()
        right_layout.addWidget(self.tabs, 1)
        self.goto_source_button = QPushButton("К источнику", self)
        self.goto_source_button.clicked.connect(self.goto_source)
        self.goto_source_button.hide()
        self.source_text = QPlainTextEdit(self)
        self.source_text.setReadOnly(True)
        self.source_text.setMaximumHeight(115)
        self.source_text.setPlaceholderText("Выберите кандидата или строку. Область источника появится на PDF.")
        self.source_text.hide()
        splitter.addWidget(right)
        splitter.setSizes([210, 520, 740])
        main.addWidget(splitter, 1)

        progress_layout = QHBoxLayout()
        self.progress_label = QLabel("Готово к работе")
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setMaximumWidth(250)
        self.cancel_button = QPushButton("Отменить обработку")
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(self.cancel_extraction)
        progress_layout.addWidget(self.progress_label, 1)
        progress_layout.addWidget(self.progress)
        progress_layout.addWidget(self.cancel_button)
        main.addLayout(progress_layout)
        self.setCentralWidget(container)
        self.statusBar().showMessage("Результаты распознавания требуют сверки с оригиналом")

    def _build_header_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.header_table = QTableWidget(0, 2)
        self.header_table.setHorizontalHeaderLabels(["Реквизит", "Принятое значение"])
        self.header_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.header_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.header_table.verticalHeader().setVisible(False)
        self.header_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.header_table.itemChanged.connect(self._header_changed)
        self.header_table.itemSelectionChanged.connect(self._header_selected)
        layout.addWidget(self.header_table, 3)
        self.header_review = QCheckBox("Реквизиты полностью сверены с оригиналами")
        self.header_review.toggled.connect(self._header_review_toggled)
        layout.addWidget(self.header_review)
        layout.addWidget(QLabel("КАНДИДАТЫ ИЗ ДОКУМЕНТОВ"))
        hint = QLabel("Для каждого реквизита выберите значение. Альтернативные номера RFI сохраняются до явного решения.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        layout.addWidget(hint)
        self.candidates_table = QTableWidget(0, 4)
        self.candidates_table.setHorizontalHeaderLabels(["Реквизит", "Кандидат", "Решение", "Источник"])
        self.candidates_table.verticalHeader().setVisible(False)
        self.candidates_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.candidates_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.candidates_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.candidates_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.candidates_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.candidates_table.itemSelectionChanged.connect(self._candidate_selected)
        self.candidates_table.itemDoubleClicked.connect(lambda _: self.accept_candidate())
        layout.addWidget(self.candidates_table, 3)
        self.accept_candidate_button = QPushButton("Принять выбранный кандидат после сверки")
        self.accept_candidate_button.clicked.connect(self.accept_candidate)
        layout.addWidget(self.accept_candidate_button)
        reject = QPushButton("Отклонить выбранный кандидат")
        reject.clicked.connect(self.reject_candidate)
        layout.addWidget(reject)
        return tab

    def _set_rows_view(self, mode):
        if not hasattr(self, "rows_table"):
            return
        coordinate_fields = {"reviewed", "material", "section", "coordinates_from", "coordinates_to", "source_page"}
        material_fields = {"reviewed", "material", "quantity_detected", "unit"}
        for column, (key, _) in enumerate(ROW_COLUMNS):
            allowed = coordinate_fields if mode == 1 else material_fields
            self.rows_table.setColumnHidden(column, mode != 0 and key not in allowed)
            if mode == 1 and key in {"coordinates_from", "coordinates_to"}:
                self.rows_table.setColumnWidth(column, 240)

    def _build_rows_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        row_tools = QHBoxLayout()
        add = QPushButton("Добавить строку")
        add.clicked.connect(self.add_row)
        row_tools.addWidget(add)
        remove = QPushButton("Удалить строку")
        remove.clicked.connect(self.delete_row)
        row_tools.addWidget(remove)
        coordinates = QPushButton("Координаты из схемы")
        coordinates.clicked.connect(self.choose_coordinates)
        row_tools.addWidget(coordinates)
        row_tools.addStretch()
        layout.addLayout(row_tools)
        hint = QLabel("После изменения строки отметка проверки снимается. Подтвержденные правки сохраняются в локальной памяти.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        layout.addWidget(hint)
        view_selector = QComboBox()
        view_selector.addItems(["Все поля", "Участки и координаты", "Материалы и количества"])
        view_selector.currentIndexChanged.connect(self._set_rows_view)
        layout.addWidget(view_selector)
        self.rows_table = QTableWidget(0, len(ROW_COLUMNS))
        self.rows_table.setHorizontalHeaderLabels([label for _, label in ROW_COLUMNS])
        self.rows_table.verticalHeader().setVisible(False)
        self.rows_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.rows_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.rows_table.itemChanged.connect(self._row_changed)
        self.rows_table.itemSelectionChanged.connect(self._row_selected)
        self.rows_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for col, (key, _) in enumerate(ROW_COLUMNS):
            self.rows_table.setColumnWidth(col, 220 if key in ("material", "work_name", "document_id") else 115)
        layout.addWidget(self.rows_table, 1)
        return tab

    def _apply_style(self):
        self.setFont(QFont("Segoe UI", 10))
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #f6f8fb; color: #223146; }
            QToolBar { background: white; border-bottom: 1px solid #dce3ed; padding: 9px; spacing: 7px; }
            QToolButton { background: #f0f4f9; border: 1px solid #dce3ed; border-radius: 6px; padding: 8px 12px; }
            QToolButton:hover, QPushButton:hover { background: #e5edf9; border-color: #93add2; }
            QPushButton { background: white; border: 1px solid #d6dfeb; border-radius: 6px; padding: 7px 9px; }
            QPushButton:checked { background: #dce9ff; border-color: #3973c9; }
            QPushButton:disabled { color: #98a4b5; background: #f0f2f5; }
            QLineEdit, QSpinBox, QComboBox { background: white; border: 1px solid #d6dfeb; border-radius: 5px; padding: 5px; }
            QTableWidget, QTreeWidget, QPlainTextEdit { background: white; border: 1px solid #dce3ed; border-radius: 6px; gridline-color: #edf0f5; selection-background-color: #dceaff; selection-color: #173b70; }
            QHeaderView::section { background: #edf2f8; padding: 8px; border: none; border-right: 1px solid #dce3ed; font-weight: 600; }
            QTabWidget::pane { border: 1px solid #dce3ed; border-radius: 6px; background: white; }
            QTabBar::tab { background: #e9eef6; border: none; padding: 10px 18px; margin-right: 4px; border-top-left-radius: 6px; border-top-right-radius: 6px; }
            QTabBar::tab:selected { background: white; color: #245ca5; font-weight: 600; }
            QLabel#title { font-size: 21px; font-weight: 650; color: #182b44; }
            QLabel#muted { color: #6a7b90; }
            QLabel#state { color: #7c520e; background: #fff1d5; border-radius: 12px; padding: 5px 12px; }
            QProgressBar { border: 1px solid #cfdaea; border-radius: 5px; background: white; text-align: center; }
            QProgressBar::chunk { background: #447dcc; border-radius: 4px; }
            QStatusBar { background: white; color: #708197; }
        """)

    def _mark_dirty(self):
        self._dirty = True
        label = self.project_path.name if self.project_path else "Новый проект"
        self.setWindowTitle(f"{label} * · RFI")
        self._update_state()

    def _update_state(self):
        self._render_model_status()
        doc=self._doc()
        ready=bool(doc and doc.status not in {'queued','processing'})
        importing=isinstance(self._worker,ExtractionWorker) and not self._reprocess_document_id
        self.confirm_document_button.setEnabled(ready and (self._thread is None or importing))
        selected_ids={i.data(0,Qt.ItemDataRole.UserRole)[0] for i in self.documents_tree.selectedItems() if i.data(0,Qt.ItemDataRole.UserRole)}
        removable=any(d.id in selected_ids and d.status not in {'queued','processing'} for d in self.project.documents) if selected_ids else ready
        self.remove_document_button.setEnabled(removable and (self._thread is None or importing))
        self.relocate_button.setEnabled(bool(self._current_document_id) and self._thread is None)
        self.force_ocr_button.setEnabled(bool(self._current_document_id) and self._thread is None)
        self.tabs.setEnabled(self._thread is None or importing and ready)
        self.export_action.setEnabled(ready and (self._thread is None or importing))

    def refresh_all(self):
        self._loading = True
        try:
            self._populate_documents()
            self._populate_header()
            self._populate_candidates()
            self._populate_rows()
        finally:
            self._loading = False
        self._update_state()

    def _populate_documents(self):
        selection={(tuple(item.data(0,Qt.ItemDataRole.UserRole)),item.parent() is None) for item in self.documents_tree.selectedItems()}
        selected = self._current_document_id
        selected_page = self.viewer.page_number
        self.documents_tree.clear()
        restore = None
        for doc in self.project.documents:
            item = QTreeWidgetItem([f"{doc.name or Path(doc.path).name}\n{STATUS_LABELS.get(doc.status, doc.status)} · {doc.page_count} стр."])
            item.setData(0, Qt.ItemDataRole.UserRole, (doc.id, 1))
            item.setToolTip(0, doc.path)
            self.documents_tree.addTopLevelItem(item)
            item.setExpanded(doc.id==self._expanded_document_id)
            for number in range(1, doc.page_count + 1):
                page = next((p for p in doc.pages if p.number == number), None)
                suffix = f" · {page.method}" if page and page.method else ""
                child = QTreeWidgetItem([f"Страница {number}{suffix}"])
                if page and page.method == 'skipped':
                    from .page_routing import LABELS
                    child.setText(0,f"Страница {number} · исключена")
                    child.setToolTip(0,f"{LABELS.get(page.kind,page.kind)}. {page.skip_reason}")
                child.setData(0, Qt.ItemDataRole.UserRole, (doc.id, number))
                item.addChild(child)
                if doc.id == selected and number == selected_page and item.isExpanded():
                    restore = child
            if doc.id == selected and restore is None:
                restore = item
        if restore is not None:
            from PySide6.QtCore import QItemSelectionModel
            self.documents_tree.setCurrentItem(restore,0,QItemSelectionModel.SelectionFlag.NoUpdate)
        for i in range(self.documents_tree.topLevelItemCount()):
            root=self.documents_tree.topLevelItem(i)
            for item in [root,*[root.child(j) for j in range(root.childCount())]]:
                if (tuple(item.data(0,Qt.ItemDataRole.UserRole)),item.parent() is None) in selection:item.setSelected(True)
        if not selection and restore is not None:restore.setSelected(True)

    def _populate_header(self):
        if 'inspection_status' in self.project.header:
            from .models import canonical_inspection_status
            self.project.header['inspection_status']=canonical_inspection_status(self.project.header['inspection_status'])
        fields = header_layout(self.project)
        self.header_table.setRowCount(len(fields))
        for index, (key,title) in enumerate(fields):
            label = QTableWidgetItem(title)
            label.setData(Qt.ItemDataRole.UserRole, key)
            label.setFlags(label.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.header_table.setItem(index, 0, label)
            value = self.project.header.get(key, "")
            value_item=QTableWidgetItem(str(value or ""))
            value_item.setToolTip(str(value or ""))
            self.header_table.setItem(index, 1, value_item)
            if (parts:=split_field(key)) and parts[0]=='material':
                for column in (0,1):
                    self.header_table.item(index,column).setBackground(QColor('#e8f0fa'))
        self.header_review.setChecked(bool(getattr(self.project, "header_reviewed", False)))

    def _populate_candidates(self):
        labels=dict(header_layout(self.project))
        self.candidates_table.setRowCount(len(self.project.candidates))
        for index, candidate in enumerate(self.project.candidates):
            selected = getattr(candidate, "selected", False)
            decision = "Принят" if selected else "Нужен выбор" if candidate.needs_review else "Рассмотрен"
            sources = "; ".join(self._evidence_caption(e) for e in candidate.evidence)
            values = [labels.get(candidate.field,field_label(candidate.field)), str(candidate.value), decision, sources or "Ручной ввод"]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if col == 1 and candidate.reason:
                    item.setToolTip(value+'\n\n'+candidate.reason)
                if selected:
                    item.setBackground(QColor("#e5f2e9"))
                elif candidate.needs_review:
                    item.setBackground(QColor("#fff7e5"))
                self.candidates_table.setItem(index, col, item)

    def _populate_rows(self):
        if self.project.sync_work_names():
            self._mark_dirty()
        self.rows_table.setRowCount(len(self.project.rows))
        for index, row in enumerate(self.project.rows):
            for col, (key, _) in enumerate(ROW_COLUMNS):
                if key == "document_id":
                    combo = QComboBox()
                    combo.addItem("Выберите документ", "")
                    for doc in self.project.documents:
                        combo.addItem(doc.name or Path(doc.path).name, doc.id)
                    combo.setCurrentIndex(max(0, combo.findData(row.document_id)))
                    combo.currentIndexChanged.connect(lambda _, r=row, c=combo: self._row_document_changed(r, c.currentData()))
                    self.rows_table.setCellWidget(index, col, combo)
                    continue
                value = getattr(row, key, "")
                item = QTableWidgetItem("" if value is None else str(value))
                if key == "reviewed":
                    item.setText("")
                    item.setFlags((item.flags() | Qt.ItemFlag.ItemIsUserCheckable) & ~Qt.ItemFlag.ItemIsEditable)
                    item.setCheckState(Qt.CheckState.Checked if row.reviewed else Qt.CheckState.Unchecked)
                self.rows_table.setItem(index, col, item)

    def _doc(self, document_id=None):
        return next((d for d in self.project.documents if d.id == (document_id or self._current_document_id)), None)

    def _document_selected(self):
        if self._loading:return
        items = self.documents_tree.selectedItems()
        if not items:
            return
        item=self.documents_tree.currentItem()
        if item not in items:item=items[-1]
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data:
            document_id, page = data
            if item.parent() is None:
                state=self.project.document_states.get(document_id)
                if state:page=state.current_page
            self._show_document(document_id, page)

    def _document_expanded(self,item):
        if self._loading or item.parent() is not None:return
        self._expanded_document_id=item.data(0,Qt.ItemDataRole.UserRole)[0]
        for index in range(self.documents_tree.topLevelItemCount()):
            other=self.documents_tree.topLevelItem(index)
            if other is not item:other.setExpanded(False)

    def _document_collapsed(self,item):
        if self._loading or item.parent() is not None:return
        if item.data(0,Qt.ItemDataRole.UserRole)[0]==self._expanded_document_id:self._expanded_document_id=''

    def _refresh_document_tree(self):
        previous=self._loading;self._loading=True
        try:self._populate_documents()
        finally:self._loading=previous

    def _refresh_document_fields(self):
        previous=self._loading;self._loading=True
        try:
            self._populate_header();self._populate_candidates();self._populate_rows()
        finally:self._loading=previous
        self._update_state()

    def _show_document(self, document_id, page=1):
        doc = self._doc(document_id)
        if doc is None:
            return
        if document_id not in self.project.document_states:workspace.initialize(self.project)
        if document_id!=self.project.active_document_id:
            workspace.activate(self.project,document_id)
            self._source_evidence=[];self._active_candidate_index=None;self._selection_bbox=None
            self.source_text.clear();self.attach_button.setEnabled(False)
            self._refresh_document_fields()
        self._current_document_id = doc.id
        try:
            from .validation import local_source_path
            source_path = local_source_path(doc.path)
            if not source_path.is_file():
                self.viewer.close_document()
                self.document_status.setText("Оригинал не найден")
                self.page_info.setText("Исходный PDF отсутствует. Укажите его новое расположение кнопкой «Найти исходный PDF».")
                self._update_state()
                return
        except ValueError as exc:
            self.viewer.close_document()
            self.document_status.setText("Недоступный источник")
            self.page_info.setText(str(exc))
            self._update_state()
            return
        self.viewer.restore_page_rotations(doc.path, doc.view_rotations)
        self.viewer.open_document(doc.path, page)
        self._update_state()
        self.document_status.setText(f"{STATUS_LABELS.get(doc.status, doc.status)}\n{doc.page_count} страниц")
        if doc.analysis_note:self.document_status.setText(self.document_status.text()+'\n'+doc.analysis_note)
        skipped = sum(p.method == 'skipped' for p in doc.pages)
        if skipped:
            self.document_status.setText(self.document_status.text()+f"\nИсключено из извлечения: {skipped}")
        self._update_state()

    def _page_loaded(self, number, total):
        state=self.project.document_states.get(self._current_document_id)
        if state:state.current_page=number
        self.page_spin.blockSignals(True)
        self.page_spin.setRange(1, max(1, total))
        self.page_spin.setValue(number)
        self.page_spin.blockSignals(False)
        self.page_total.setText(f"/ {total}")
        self._selection_bbox = None
        self.attach_button.setEnabled(False)
        doc = self._doc()
        page = next((p for p in doc.pages if p.number == number), None) if doc else None
        info = f"{doc.name} · страница {number}" if doc else f"Страница {number}"
        if page:
            info += f" · {page.method or 'без извлечения'}"
            if page.warnings:
                info += "\n" + "; ".join(page.warnings)
        self.page_info.setText(info)

    def _zoom_changed(self, text):
        if text == "По размеру":
            self.viewer.fit_page()
        else:
            self.viewer.set_zoom(int(text.rstrip("%")))

    def _sync_viewer_zoom(self, value):
        self.zoom.blockSignals(True)
        self.zoom.setCurrentText(f"{value}%" if value else "По размеру")
        self.zoom.blockSignals(False)

    def _page_rotated(self, page, angle):
        doc = self._doc()
        if doc:
            doc.view_rotations[str(page)] = angle
            self._mark_dirty()

    def _header_changed(self, item):
        if self._loading or item.column() != 1:
            return
        field = self.header_table.item(item.row(), 0).data(Qt.ItemDataRole.UserRole)
        value = item.text().strip()
        if field not in self.project.header_originals:
            original=self.project.header.get(field,"")
            if not original:
                values={c.original_value or c.value for c in self.project.candidates if c.field==field and c.evidence}
                original=next(iter(values)) if len(values)==1 else ""
            if original:
                self.project.header_originals[field]=original
        self.project.header[field] = value
        for candidate in self.project.candidates:
            if candidate.field == field:
                candidate.selected = False
                candidate.needs_review = False
        manual = Candidate(field=field, value=value, evidence=[], needs_review=False, selected=True)
        if hasattr(manual, "reason"):
            manual.reason = "Введено вручную; требуется сверка реквизитов"
        self.project.candidates.append(manual)
        self.project.header_reviewed = False
        self._loading = True
        self.header_review.setChecked(False)
        self._populate_candidates()
        if field == "work_name":
            self._populate_rows()
        self._loading = False
        self._mark_dirty()

    def _header_selected(self):
        if self._loading:
            return
        index = self.header_table.currentRow()
        if index < 0:
            return
        self._active_candidate_index = None
        field = self.header_table.item(index, 0).data(Qt.ItemDataRole.UserRole)
        selected = next((c for c in self.project.candidates if c.field == field and getattr(c, "selected", False)), None)
        self._display_evidence(selected.evidence if selected else [], "Принятое значение реквизита")

    def _candidate_selected(self):
        if self._loading:
            return
        index = self.candidates_table.currentRow()
        if 0 <= index < len(self.project.candidates):
            self._active_candidate_index = index
            candidate = self.project.candidates[index]
            self._display_evidence(candidate.evidence, f"{field_label(candidate.field)}: {candidate.value}")

    def accept_candidate(self):
        index = self.candidates_table.currentRow()
        if index < 0 or index >= len(self.project.candidates):
            QMessageBox.information(self, "Выбор значения", "Выберите строку кандидата после сверки с оригиналом.")
            return
        chosen = self.project.candidates[index]
        self.project.header_originals[chosen.field] = chosen.original_value or chosen.value
        for candidate in self.project.candidates:
            if candidate.field == chosen.field:
                candidate.selected = candidate is chosen
                candidate.needs_review = False
        self.project.header[chosen.field] = chosen.value
        self.project.header_reviewed = False
        self._loading = True
        self._populate_header()
        self._populate_candidates()
        self.candidates_table.selectRow(index)
        if chosen.field == "work_name":
            self._populate_rows()
        self._loading = False
        if (parts:=split_field(chosen.field)) and parts[0]=='material':
            for row in range(self.header_table.rowCount()):
                if self.header_table.item(row,0).data(Qt.ItemDataRole.UserRole)==chosen.field:
                    self.header_table.scrollToItem(self.header_table.item(row,0),QAbstractItemView.ScrollHint.PositionAtTop)
                    break
        self._mark_dirty()
        self._display_evidence(chosen.evidence, "Принято после сверки")

    def _header_review_toggled(self, checked):
        if self._loading:
            return
        if checked:
            unresolved = [c for c in self.project.candidates if c.needs_review]
            if unresolved:
                QMessageBox.information(self, "Не все кандидаты рассмотрены", "Сначала примите или уточните значения в таблице кандидатов. Одно нажатие не подтверждает все распознанные данные.")
                self.header_review.blockSignals(True)
                self.header_review.setChecked(False)
                self.header_review.blockSignals(False)
                return
            if not str(self.project.header.get("rfi_number", "")).strip():
                QMessageBox.information(self, "Номер RFI", "Выберите или введите номер RFI перед подтверждением реквизитов.")
                self.header_review.blockSignals(True)
                self.header_review.setChecked(False)
                self.header_review.blockSignals(False)
                return
        self.project.header_reviewed = checked
        if checked:
            self._remember_corrections(self._memory.learn_header,workspace.view(self.project))
        self._mark_dirty()

    def reject_candidate(self):
        index = self.candidates_table.currentRow()
        if not 0 <= index < len(self.project.candidates):
            return
        candidate = self.project.candidates[index]
        candidate.needs_review = False
        if candidate.selected:
            candidate.selected = False
            self.project.header.pop(candidate.field, None)
        self.project.header_reviewed = False
        self._loading = True
        self._populate_candidates()
        self._populate_header()
        if candidate.field == "work_name":
            self._populate_rows()
        self._loading = False
        self._mark_dirty()

    def _row_changed(self, item):
        if self._loading or item.row() >= len(self.project.rows):
            return
        row = self.project.rows[item.row()]
        key = ROW_COLUMNS[item.column()][0]
        if key == "reviewed":
            row.reviewed = item.checkState() == Qt.CheckState.Checked
            if row.reviewed:
                self._remember_corrections(self._memory.learn_row,self.project,row)
        else:
            from .learning import ROW_FIELDS
            for field in ROW_FIELDS:
                row.original_values.setdefault(field, str(getattr(row, field)))
            value = item.text().strip()
            if key == "source_page":
                if value and (not value.isdigit() or int(value) < 1):
                    QMessageBox.information(self, "Номер страницы", "Введите положительный номер страницы или оставьте поле пустым.")
                    self._loading = True
                    item.setText(str(row.source_page or ""))
                    self._loading = False
                    return
                value = int(value) if value else None
            setattr(row, key, value)
            if key == "work_name":
                row.work_name_origin = "manual"
            if key == "source_page":
                row.evidence = [Evidence(document_id=row.document_id, page=value, text="Страница назначена вручную", method="manual")] if row.document_id and value else []
            row.reviewed = False
            self._loading = True
            self.rows_table.item(item.row(), 0).setCheckState(Qt.CheckState.Unchecked)
            self._loading = False
        self._mark_dirty()
        if key == "source_page":
            self._row_selected()

    def _row_document_changed(self, row, document_id):
        if self._loading:
            return
        row.document_id = document_id or ""
        row.source_page = None
        row.evidence = []
        row.original_values = {}
        row.reviewed = False
        index = next((i for i, r in enumerate(self.project.rows) if r.id == row.id), -1)
        if index >= 0:
            self._loading = True
            self.rows_table.item(index, 0).setCheckState(Qt.CheckState.Unchecked)
            page_col = next(i for i, (key, _) in enumerate(ROW_COLUMNS) if key == "source_page")
            self.rows_table.item(index, page_col).setText("")
            self._loading = False
        self._mark_dirty()
        self._row_selected()

    def _row_selected(self):
        if self._loading:
            return
        index = self.rows_table.currentRow()
        if 0 <= index < len(self.project.rows):
            row = self.project.rows[index]
            evidence = list(row.evidence)
            if not evidence and row.document_id and row.source_page:
                evidence = [Evidence(document_id=row.document_id, page=row.source_page, text="Страница назначена вручную", method="manual")]
            self._display_evidence(evidence, row.material or row.work_name or "Строка состава работ")

    def _tab_changed(self, _):
        if not hasattr(self, "source_text"):
            return
        if self.tabs.currentIndex() == 0:
            self._candidate_selected()
        else:
            self._row_selected()

    def add_row(self):
        row = MaterialRow(document_id=self._current_document_id, source_page=self.viewer.page_number if self._current_document_id else None)
        self.project.rows.append(row)
        self._loading = True
        self._populate_rows()
        self._loading = False
        self.tabs.setCurrentIndex(1)
        self.rows_table.selectRow(len(self.project.rows) - 1)
        self._mark_dirty()

    def delete_row(self):
        index = self.rows_table.currentRow()
        if 0 <= index < len(self.project.rows):
            self.project.rows.pop(index)
            self._loading = True
            self._populate_rows()
            self._loading = False
            self._mark_dirty()

    def _evidence_caption(self, evidence):
        doc = self._doc(evidence.document_id)
        return f"{doc.name if doc else 'Документ недоступен'}, стр. {evidence.page}"

    def _display_evidence(self, evidence, prefix=""):
        self._source_evidence = list(evidence)
        chunks = [prefix] if prefix else []
        for item in evidence:
            chunks.append(f"{self._evidence_caption(item)} · {item.method or 'источник'}\n{item.text or ''}")
        if not evidence:
            chunks.append("Область источника не привязана. Её можно выделить на PDF и привязать к выбранному значению.")
        self.source_text.setPlainText("\n\n".join(chunks))
        self.goto_source_button.setEnabled(bool(evidence))
        if evidence:
            self.goto_source()
        else:
            self.viewer.set_evidence([])

    def goto_source(self):
        if not self._source_evidence:
            return
        evidence = self._source_evidence[0]
        self._show_document(evidence.document_id, evidence.page)
        self.viewer.set_evidence([e.bbox for e in self._source_evidence if e.document_id == evidence.document_id and e.page == evidence.page and e.bbox])

    def _region_selected(self, bbox):
        self._selection_bbox = bbox
        self.attach_button.setEnabled(self._thread is None)
        self.region_button.setChecked(False)
        self.statusBar().showMessage("Область выделена. Привяжите её к выбранному реквизиту или строке.")

    def attach_source(self):
        if not self._selection_bbox or not self._current_document_id:
            return
        evidence = Evidence(document_id=self._current_document_id, page=self.viewer.page_number, bbox=self._selection_bbox, text="Область указана пользователем", method="manual")
        if self.tabs.currentIndex() == 1:
            index = self.rows_table.currentRow()
            if not 0 <= index < len(self.project.rows):
                QMessageBox.information(self, "Источник", "Выберите строку состава работ.")
                return
            row = self.project.rows[index]
            row.evidence.append(evidence)
            row.document_id = evidence.document_id
            row.source_page = evidence.page
            row.reviewed = False
            self._loading = True
            self._populate_rows()
            self.rows_table.selectRow(index)
            self._loading = False
        else:
            candidate_index = self._active_candidate_index
            if candidate_index is not None and 0 <= candidate_index < len(self.project.candidates):
                candidate = self.project.candidates[candidate_index]
            else:
                header_index = self.header_table.currentRow()
                if header_index < 0:
                    QMessageBox.information(self, "Источник", "Выберите реквизит или кандидата.")
                    return
                field = self.header_table.item(header_index, 0).data(Qt.ItemDataRole.UserRole)
                candidate = next((c for c in self.project.candidates if c.field == field and getattr(c, "selected", False)), None)
                if candidate is None:
                    candidate = Candidate(field=field, value=str(self.project.header.get(field, "")), needs_review=True)
                    self.project.candidates.append(candidate)
            candidate.evidence.append(evidence)
            candidate.needs_review = True
            self.project.header_reviewed = False
            self._loading = True
            self.header_review.setChecked(False)
            self._populate_candidates()
            self._loading = False
        self._mark_dirty()
        self._display_evidence([evidence], "Источник привязан; значение нужно сверить")

    def add_pdfs(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Добавить PDF", self._settings.value("last_directory", ""), "PDF (*.pdf)")
        if paths:
            self._settings.setValue("last_directory", str(Path(paths[0]).parent))
            self.import_paths(paths)

    def import_paths(self, paths, *, force_ocr=False):
        importing=isinstance(self._worker,ExtractionWorker) and not self._reprocess_document_id
        if self._thread is not None and not importing:
            QMessageBox.information(self,'Обработка','Дождитесь завершения проверки оригинала.')
            return
        existing={str(Path(d.path).resolve()).casefold():d for d in self.project.documents}
        fresh=[];seen=set()
        for value in paths:
            path=str(Path(value).resolve());key=path.casefold()
            if key in seen:continue
            seen.add(key)
            if key not in existing:fresh.append(path)
        if not fresh:
            if paths:
                doc=existing.get(str(Path(paths[0]).resolve()).casefold())
                if doc:
                    state=self.project.document_states.get(doc.id)
                    self._show_document(doc.id,state.current_page if state else 1)
            return
        workspace.store_active(self.project)
        first_import=not self.project.documents
        draft=workspace.state_from(self.project) if first_import else None
        for path in fresh:
            count=0
            try:
                with fitz.open(path) as pdf:count=len(pdf)
            except Exception:pass
            doc=DocumentRecord(path=path,name=Path(path).name,page_count=count,status='queued')
            self.project.documents.append(doc)
            self.project.document_states[doc.id]=draft if draft is not None else DocumentState(
                supplied_fields_initialized=True,material_fields_version=MATERIAL_FIELDS_VERSION)
            draft=None
        self._mark_dirty();self._refresh_document_tree()
        if first_import:
            self._show_document(self.project.documents[0].id,1)
            self._refresh_document_tree()
        if self._thread is not None:
            self._import_queue.append((fresh,force_ocr))
            self.progress_label.setText(f'Добавлено в очередь: {len(fresh)} PDF')
            return
        self._pending_paths=fresh
        self._received_document_ids=set()
        self._reprocess_document_id=None
        self._launch_extraction(fresh,force_ocr=force_ocr)

    def _launch_extraction(self, paths, *, force_ocr=False, document_id=None):
        self._cancel_event = threading.Event()
        self._thread = QThread(self)
        ids={d.path:d.id for d in self.project.documents if d.path in paths}
        self._worker = ExtractionWorker(paths, self._cancel_event, force_ocr, document_id=document_id,document_ids=ids)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._extraction_progress)
        self._worker.document_ready.connect(self._document_extracted)
        self._worker.document_started.connect(self._document_started)
        self._worker.completed.connect(self._extraction_done)
        self._worker.failed.connect(self._extraction_failed)
        self._worker.completed.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._worker.completed.connect(self._worker.deleteLater)
        self._worker.failed.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread_finished)
        self._thread.finished.connect(self._thread.deleteLater)
        self._set_busy(True)
        self._thread.start()

    def open_paths(self, paths):
        """Launcher-compatible alias; import is always asynchronous."""
        self.import_paths(paths)

    def _set_busy(self, busy):
        importing=busy and isinstance(self._worker,ExtractionWorker) and not self._reprocess_document_id
        self.documents_tree.import_enabled = not busy or importing
        self.documents_tree.setEnabled(not busy or importing or bool(self._reprocess_document_id))
        for action in (self.add_action, self.open_action, self.save_action, self.export_action):
            action.setEnabled(not busy)
        self.add_action.setEnabled(not busy or importing)
        self.progress.setVisible(busy)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        self.confirm_document_button.setEnabled(not busy and bool(self._current_document_id))
        self.remove_document_button.setEnabled(not busy and bool(self._current_document_id))
        self.relocate_button.setEnabled(not busy and bool(self._current_document_id))
        self.force_ocr_button.setEnabled(not busy and bool(self._current_document_id))
        doc=self._doc()
        self.tabs.setEnabled(not busy or importing and bool(doc and doc.status not in {'queued','processing'}))
        self.attach_button.setEnabled(not busy and self._selection_bbox is not None)
        if busy:
            self.progress.setRange(0, 0)
            self.progress_label.setText("Подготовка документов…")
        self._update_state()

    def _extraction_progress(self, done, total, message):
        self._local_stage=bool(message and "Qwen на этом ПК" in message)
        self._render_model_status()
        if self._local_stage:
            self.progress.setRange(0,0)
        elif total > 0:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
        self.progress_label.setText(message or f"Обработано страниц: {done}/{total}")

    def _document_started(self,path):
        doc=next((d for d in self.project.documents if d.path==path),None)
        if doc:doc.status='processing'
        self._refresh_document_tree();self._update_state()

    def cancel_extraction(self):
        if self._cancel_event:
            self._cancel_event.set()
            self.cancel_button.setEnabled(False)
            self.progress_label.setText("Отмена: ожидается завершение текущей операции…")

    def _document_extracted(self, result):
        if not result.documents:return
        incoming=result.documents[0]
        old=next((d for d in self.project.documents if str(Path(d.path).resolve()).casefold()==str(Path(incoming.path).resolve()).casefold()),None)
        if old and old.id!=incoming.id:
            previous_id=incoming.id;incoming.id=old.id
            for c in result.candidates:
                for e in c.evidence:
                    if e.document_id==previous_id:e.document_id=old.id
            for row in result.rows:
                if row.document_id==previous_id:row.document_id=old.id
                for e in row.evidence:
                    if e.document_id==previous_id:e.document_id=old.id
            if previous_id in result.document_states:
                result.document_states[incoming.id]=result.document_states.pop(previous_id)
        if incoming.id in self._received_document_ids:return
        workspace.store_active(self.project)
        if old:
            incoming.view_rotations=dict(old.view_rotations)
            self.project.documents=[incoming if d.id==old.id else d for d in self.project.documents]
        else:self.project.documents.append(incoming)
        scoped=workspace.view(result,incoming.id) if result.document_states else result
        previous=self.project.document_states.get(incoming.id)
        if previous and (previous.header or previous.candidates):
            scoped.header=dict(previous.header)
            scoped.header_originals=dict(previous.header_originals)
            scoped.candidates=[*previous.candidates,*scoped.candidates]
        scoped.header_reviewed=False
        scoped.material_fields_version=MATERIAL_FIELDS_VERSION
        scoped.supplied_fields_initialized=True
        workspace.put(self.project,incoming.id,scoped)
        self._received_document_ids.add(incoming.id)
        self._refresh_document_tree()
        if self.project.active_document_id==incoming.id:
            self._refresh_document_fields()
            self._show_document(incoming.id,self.project.document_states[incoming.id].current_page)
        elif not self.project.active_document_id:
            self._show_document(incoming.id,1)
        self._mark_dirty()

    def _extraction_done(self, result):
        if self._reprocess_document_id:
            self._merge_reprocessed_document(result,self._reprocess_document_id)
            return
        for incoming in result.documents:
            if incoming.id in self._received_document_ids:continue
            scoped=workspace.view(result,incoming.id) if result.document_states else Project(
                documents=[incoming],candidates=[c for c in result.candidates if not c.evidence or any(e.document_id==incoming.id for e in c.evidence)],
                rows=[r for r in result.rows if r.document_id==incoming.id])
            self._document_extracted(scoped)
        cancelled=bool(self._cancel_event and self._cancel_event.is_set())
        pending={str(Path(path).resolve()).casefold() for path in self._pending_paths}
        for doc in self.project.documents:
            if str(Path(doc.path).resolve()).casefold() in pending and doc.status in {'queued','processing'}:
                doc.status='cancelled' if cancelled else 'error'
        self._refresh_document_tree();self._update_state()
        self.progress_label.setText('Обработка отменена. Готовые данные сохранены.' if cancelled else
                                    f'Готово PDF: {len(result.documents)}. Данные каждого документа сохранены отдельно.')
        incomplete=sum(d.status in {'partial','error'} for d in result.documents)
        if incomplete and not cancelled:
            self.progress_label.setText(f'Неполная обработка PDF: {incomplete}. Полученные данные сохранены; схемы требуют дополнительного чтения.')
        self._mark_dirty()

    def _extraction_failed(self, message):
        pending = set(self._pending_paths)
        for doc in self.project.documents:
            if doc.path in pending and doc.status in {'queued','processing'}:
                doc.status = "error"
        self.refresh_all()
        self.progress_label.setText("Обработка завершилась с ошибкой")
        self._show_problem(message)

    def _thread_finished(self):
        self._local_stage=False
        self._render_model_status()
        cancelled=bool(self._cancel_event and self._cancel_event.is_set())
        self._worker = None
        self._thread = None
        self._reprocess_document_id = None
        self._set_busy(False)
        self._update_state()
        if cancelled:
            queued={path for paths,_ in self._import_queue for path in paths}
            for doc in self.project.documents:
                if doc.path in queued and doc.status=='queued':doc.status='cancelled'
            self._import_queue.clear()
            self._refresh_document_tree()
        if self._import_queue and not self._close_when_finished:
            paths,force=self._import_queue.pop(0)
            self._pending_paths=paths;self._received_document_ids=set()
            self._launch_extraction(paths,force_ocr=force)
            return
        if self._revalidate_after_thread:
            self._revalidate_after_thread = False
            self._validate_loaded_sources()
            return
        if self._close_when_finished:
            self.close()

    def reprocess_with_ocr(self):
        doc = self._doc()
        if doc is None or self._thread is not None:
            return
        answer = QMessageBox.question(
            self, "Повторное распознавание OCR",
            f"Повторно распознать запрос и схемы «{doc.name}» по изображению? Журналы сварки и входной контроль исключаются по содержимому.\n\n"
            "Автоматически извлечённые кандидаты и строки этого документа будут заменены, включая их правки. "
            "Строки, добавленные вручную, сохранятся. Связанные отметки сверки будут сняты. "
            "При отмене останутся частичные новые результаты.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.start_reprocess(doc.id)

    def start_reprocess(self, document_id):
        """Start an explicitly confirmed forced-OCR replacement, keeping the document ID."""
        if self._thread is not None:
            return False
        doc = self._doc(document_id)
        if doc is None:
            return False
        from .validation import local_source_path
        try:
            path = local_source_path(doc.path)
            if not path.is_file():
                raise ValueError("Оригинал PDF не найден. Сначала укажите его расположение.")
        except ValueError as exc:
            self._show_problem(str(exc))
            return False
        self._reprocess_document_id = doc.id
        self._pending_paths = [doc.path]
        doc.status = "processing"
        scoped=workspace.view(self.project,doc.id)
        scoped.header_reviewed = False
        for candidate in scoped.candidates:
            if any(e.document_id == doc.id for e in candidate.evidence):
                candidate.needs_review = True
        for row in scoped.rows:
            if row.document_id == doc.id or any(e.document_id == doc.id for e in row.evidence):
                row.reviewed = False
        workspace.put(self.project,doc.id,scoped)
        self._mark_dirty()
        self.refresh_all()
        self._launch_extraction([str(path)], force_ocr=True, document_id=doc.id)
        return True

    def _merge_reprocessed_document(self, result, document_id):
        if not result.documents:
            self._extraction_failed("Повторное OCR не вернуло документ")
            return
        target=workspace.view(self.project,document_id)
        old = self._doc(document_id)
        incoming = result.documents[0]
        incoming.id = document_id
        if old:
            incoming.view_rotations = dict(old.view_rotations)
        changed = bool(old and old.sha256 != incoming.sha256)

        def automatic(evidence):
            return any(e.document_id == document_id and not e.method.startswith("manual") for e in evidence)

        removed = [c for c in target.candidates if automatic(c.evidence)]
        old_slots=sorted({p[1] for c in removed if (p:=split_field(c.field))})
        from .material_fields import field_key,max_slot
        next_slot=max_slot(target.candidates)+1
        slot_map={}
        for candidate in result.candidates:
            if parts:=split_field(candidate.field):
                if parts[1] not in slot_map:
                    slot_map[parts[1]]=old_slots[parts[1]-1] if parts[1]<=len(old_slots) else next_slot
                    if parts[1]>len(old_slots):next_slot+=1
                candidate.field=field_key(parts[0],slot_map[parts[1]],parts[2])
        target.candidates = [c for c in target.candidates if not automatic(c.evidence)]
        target.rows = [r for r in target.rows if not automatic(r.evidence)]
        for candidate in removed:
            if candidate.selected and not any(c.field == candidate.field and c.selected for c in target.candidates):
                target.header.pop(candidate.field, None)
        target.documents = [incoming if doc.id == document_id else doc for doc in target.documents]
        if changed:
            for candidate in target.candidates:
                for evidence in candidate.evidence:
                    if evidence.document_id == document_id:
                        evidence.bbox, evidence.text, evidence.method = None, "Источник изменился; требуется сверка", "manual_pending"
                        candidate.needs_review = True
            for row in target.rows:
                for evidence in row.evidence:
                    if evidence.document_id == document_id:
                        evidence.bbox, evidence.text, evidence.method = None, "Источник изменился; требуется сверка", "manual_pending"
        target.candidates.extend(result.candidates)
        target.rows.extend(result.rows)
        target.header_reviewed = False
        self.project.documents=[incoming if d.id==document_id else d for d in self.project.documents]
        workspace.put(self.project,document_id,target)
        self._source_issues = []
        self._current_document_id = document_id
        self.viewer.close_document()
        self._mark_dirty()
        self.refresh_all()
        self._show_document(document_id, 1)
        cancelled = bool(self._cancel_event and self._cancel_event.is_set())
        self.progress_label.setText("OCR отменён. Сохранены частичные новые результаты; требуется сверка." if cancelled else "Повторное OCR завершено. Проверьте новые кандидаты и строки.")
        if incoming.status=='partial' and not cancelled:
            self.progress_label.setText('Повторная обработка неполная: не все данные схем прочитаны. Полученные кандидаты сохранены.')

    def _validate_loaded_sources(self):
        if not self.project.documents:
            return
        self._cancel_event = threading.Event()
        self._thread = QThread(self)
        self._worker = SourceValidationWorker(self.project)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.completed.connect(self._loaded_sources_validated)
        self._worker.failed.connect(self._loaded_sources_failed)
        self._worker.completed.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._worker.completed.connect(self._worker.deleteLater)
        self._worker.failed.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread_finished)
        self._thread.finished.connect(self._thread.deleteLater)
        self._set_busy(True)
        self.cancel_button.setVisible(False)
        self.progress_label.setText("Проверка оригиналов и контрольных сумм…")
        self._thread.start()

    def _loaded_sources_validated(self, issues):
        self._source_issues = list(issues)
        self.refresh_all()
        if issues:
            self._mark_dirty()
            self.progress_label.setText("Есть изменения или недоступные оригиналы. Отметки сверки сброшены; откройте проверку данных.")
        else:
            self.progress_label.setText("Оригиналы доступны, контрольные суммы совпадают")

    def _loaded_sources_failed(self, message):
        self.project.header_reviewed = False
        self.refresh_all()
        self._mark_dirty()
        self.progress_label.setText("Не удалось проверить оригиналы")
        self._show_problem(message)

    def confirm_document(self):
        doc = self._doc()
        if doc is None:
            return
        if doc.page_count < 1:
            QMessageBox.information(self, "Документ недоступен", "Число страниц не определено. Повторно импортируйте доступный PDF перед подтверждением сверки.")
            return
        answer = QMessageBox.question(self, "Ручная сверка документа", f"Подтвердить, что все {doc.page_count} страниц документа «{doc.name}» сверены вручную, включая пропущенные или нераспознанные области?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            doc.status = "reviewed"
            doc.cancelled = False
            self._mark_dirty()
            self.refresh_all()
            self.document_status.setText(f"Сверен человеком\n{doc.page_count} страниц")

    def _clear_candidate_values(self):
        self.project.candidates.clear()
        self.project.header.clear()
        self.project.header_originals.clear()
        self.project.header_reviewed = False
        # Keep an intentional reset from being undone by old-session migration.
        self.project.supplied_fields_initialized = True
        self.project.material_fields_version = MATERIAL_FIELDS_VERSION
        self._active_candidate_index = None
        self._source_evidence = []
        self._source_issues = []
        self._selection_bbox = None
        self.source_text.clear()
        self.attach_button.setEnabled(False)
        self.region_button.setChecked(False)

    def remove_document(self):
        selected={item.data(0,Qt.ItemDataRole.UserRole)[0] for item in self.documents_tree.selectedItems() if item.data(0,Qt.ItemDataRole.UserRole)}
        if not selected and self._doc():selected={self._doc().id}
        docs=[d for d in self.project.documents if d.id in selected and d.status not in {'queued','processing'}]
        doc=docs[0] if docs else None
        ids={d.id for d in docs}
        active=self._current_document_id
        importing=isinstance(self._worker,ExtractionWorker) and not self._reprocess_document_id
        if doc is None or self._thread is not None and not importing or doc.status in {'queued','processing'}:return
        text=(f'Убрать «{doc.name}» и его данные?' if len(docs)==1 else f'Убрать выбранные PDF ({len(docs)}) и их данные?')+' Исходные файлы на диске и результаты остальных PDF сохранятся.'
        skipped=len(selected-ids)
        if skipped:text+=f' Документы в очереди или обработке ({skipped}) останутся.'
        if QMessageBox.question(self,'Убрать документ',text,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        workspace.store_active(self.project)
        index=next(i for i,d in enumerate(self.project.documents) if d.id==doc.id)
        self.project.documents=[d for d in self.project.documents if d.id not in ids]
        for key in ids:self.project.document_states.pop(key,None)
        for state in self.project.document_states.values():
            for row in state.rows:
                if any(e.document_id in ids for e in row.evidence):
                    row.reviewed=False;state.header_reviewed=False
                    row.evidence=[e for e in row.evidence if e.document_id not in ids]
            for c in state.candidates:
                if any(e.document_id in ids for e in c.evidence):c.needs_review=True;state.header_reviewed=False
        self._current_document_id='';self.project.active_document_id=''
        self._source_evidence=[];self._source_issues=[];self._active_candidate_index=None;self._selection_bbox=None
        self.source_text.clear();self.attach_button.setEnabled(False);self.viewer.close_document()
        if self._expanded_document_id in ids:self._expanded_document_id=''
        if self.project.documents:
            next_doc=next((d for d in self.project.documents if d.id==active),self.project.documents[min(index,len(self.project.documents)-1)])
            workspace.activate(self.project,next_doc.id)
            self._current_document_id=next_doc.id
        else:
            for key in workspace.FIELDS:setattr(self.project,key,getattr(Project(),key))
            self.project.supplied_fields_initialized=True;self.project.material_fields_version=MATERIAL_FIELDS_VERSION
            self.page_spin.setRange(1,1);self.page_spin.setValue(1);self.page_total.setText('/ 0')
            self.document_status.setText('Добавьте PDF для начала работы')
        self._mark_dirty();self.refresh_all()
        if self._current_document_id:
            self._show_document(self._current_document_id,self.project.document_states[self._current_document_id].current_page)
        self.progress_label.setText('Документ и его данные убраны. Остальные результаты сохранены.')

    def relocate_source(self):
        doc = self._doc()
        if doc is None or self._thread is not None:
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Выбрать локальный оригинал PDF", str(Path(doc.path).parent), "PDF (*.pdf)")
        if not filename:
            return
        self._relocating_document_id = doc.id
        self._cancel_event = threading.Event()
        self._thread = QThread(self)
        self._worker = SourceProbeWorker(filename, self._cancel_event)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.completed.connect(self._relocation_probed)
        self._worker.failed.connect(self._show_problem)
        self._worker.completed.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._worker.completed.connect(self._worker.deleteLater)
        self._worker.failed.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread_finished)
        self._thread.finished.connect(self._thread.deleteLater)
        self._set_busy(True)
        self.progress_label.setText("Проверка выбранного оригинала PDF…")
        self._thread.start()

    def _relocation_probed(self, info):
        if info.get("cancelled"):
            self.progress_label.setText("Поиск оригинала отменён")
            return
        doc = self._doc(self._relocating_document_id)
        if doc is None:
            return
        changed = doc.sha256.lower() != info["sha256"].lower()
        if changed:
            answer = QMessageBox.question(self, "Содержимое PDF отличается", "Выбранный PDF отличается от сохранённого оригинала. Заменить источник?\n\nИзвлечённый текст и области этого PDF будут очищены. Все связанные отметки сверки будут сняты. Понадобится полная повторная ручная сверка документа и значений.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                self.progress_label.setText("Источник оставлен без изменений")
                return
        self._apply_relocation(doc.id, info, allow_changed=changed)
        self._revalidate_after_thread = True

    def _apply_relocation(self, document_id, info, *, allow_changed=False):
        """Apply an already probed local PDF. Changed bytes require explicit consent."""
        from .validation import local_source_path
        local_source_path(info["path"])
        doc = self._doc(document_id)
        target=workspace.view(self.project,document_id)
        if doc is None:
            return False
        changed = doc.sha256.lower() != info["sha256"].lower()
        if changed and not allow_changed:
            return False
        if self._current_document_id == doc.id:
            self.viewer.close_document()
        doc.path = info["path"]
        doc.name = Path(info["path"]).name
        if changed:
            doc.sha256 = info["sha256"]
            doc.page_count = info["page_count"]
            doc.pages = []
            doc.status = "partial"
            doc.cancelled = False
            doc.warnings.append("Источник заменён другим содержимым; необходима полная ручная сверка")
            target.header_reviewed = False
            for candidate in target.candidates:
                affected = [e for e in candidate.evidence if e.document_id == doc.id]
                if affected:
                    candidate.needs_review = True
                    for evidence in affected:
                        evidence.bbox = None
                        evidence.text = "Источник заменён; требуется повторная сверка"
                        evidence.method = "manual_pending"
            for row in target.rows:
                affected = [e for e in row.evidence if e.document_id == doc.id]
                if row.document_id == doc.id or affected:
                    row.reviewed = False
                if row.document_id == doc.id and row.source_page and row.source_page > doc.page_count:
                    row.source_page = None
                for evidence in affected:
                    evidence.bbox = None
                    evidence.text = "Источник заменён; требуется повторная сверка"
                    evidence.method = "manual_pending"
        workspace.put(self.project,document_id,target)
        self._source_issues = []
        self._mark_dirty()
        self.refresh_all()
        self._show_document(doc.id, 1)
        self.progress_label.setText("Путь к оригиналу обновлён" if not changed else "Источник заменён. Необходима повторная сверка.")
        return True

    def search_pages(self):
        query = self.search_edit.text().strip()
        if not query:
            return
        matches = []
        for doc in self.project.documents:
            for page in doc.pages:
                searchable = page.text or "\n".join(e.text for e in page.evidence)
                position = searchable.casefold().find(query.casefold())
                if position >= 0:
                    snippet = searchable[max(0, position - 50):position + len(query) + 100].replace("\n", " ")
                    matches.append((doc, page, snippet))
        if not matches:
            QMessageBox.information(self, "Поиск", "Совпадений в извлечённом тексте нет. Нераспознанные области нужно просмотреть на оригинале.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Результаты поиска: {len(matches)}")
        dialog.resize(750, 450)
        layout = QVBoxLayout(dialog)
        listing = QListWidget()
        for doc, page, snippet in matches:
            listing.addItem(f"{doc.name} · стр. {page.number}\n{snippet}")
        layout.addWidget(listing)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        listing.itemDoubleClicked.connect(lambda _: dialog.accept())
        layout.addWidget(buttons)
        listing.setCurrentRow(0)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            doc, page, _ = matches[max(0, listing.currentRow())]
            self._show_document(doc.id, page.number)
            self.highlight_page_search(query, page)

    def highlight_page_search(self, query, page=None):
        """Use native text rectangles first, then the saved OCR source regions."""
        if self.viewer.search(query):
            return True
        if page is None:
            doc = self._doc()
            page = next((p for p in doc.pages if p.number == self.viewer.page_number), None) if doc else None
        if page is None:
            return False
        normalized = re.sub(r"\s+", " ", query).strip().casefold()
        boxes = [e.bbox for e in page.evidence if e.bbox and normalized in re.sub(r"\s+", " ", e.text).casefold()]
        if boxes:
            self.viewer.set_evidence(boxes)
            self.statusBar().showMessage("Совпадение найдено в извлечённом тексте; подсвечена область OCR.", 7000)
            return True
        self.statusBar().showMessage("Текст найден на странице; точная область совпадения недоступна.", 7000)
        return False

    def page_text_content(self):
        doc = self._doc()
        if doc is None:
            return "Документ не выбран."
        page = next((p for p in doc.pages if p.number == self.viewer.page_number), None)
        if page is None:
            return f"{doc.name} · страница {self.viewer.page_number}\n\nСтраница ещё не обработана."
        if page.method == 'skipped':
            return f"{doc.name} · страница {page.number}\n\nИзвлечение данных исключено: {page.skip_reason}.\nСтраница доступна для просмотра.\n\nПредварительное чтение заголовка:\n{page.text}"
        warnings = "\n".join(f"• {warning}" for warning in page.warnings)
        text = page.text or "\n".join(e.text for e in page.evidence) or "Текст не извлечён."
        return f"{doc.name} · страница {page.number}\nМетод: {page.method or 'не указан'}\n" + (f"\nЗамечания:\n{warnings}\n" if warnings else "") + f"\nИзвлечённый текст:\n\n{text}"

    def show_page_text(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Текст страницы")
        dialog.resize(850, 650)
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(self.page_text_content())
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def choose_coordinates(self):
        index = self.rows_table.currentRow()
        if not 0 <= index < len(self.project.rows):
            QMessageBox.information(self, "Координаты", "Выберите строку состава работ.")
            return
        row = self.project.rows[index]
        doc = self._doc(row.document_id or self._current_document_id)
        number = row.source_page or self.viewer.page_number
        page = next((p for p in doc.pages if p.number == number), None) if doc else None
        from .form_parser import parse_coordinate_points
        entries = []
        for source in self.project.documents:
            for source_page in source.pages:
                for point in parse_coordinate_points(source_page, suggest_axes=True):
                    entries.append((source, source_page.number, point))
        entries.sort(key=lambda entry: (entry[0].id != row.document_id, entry[1] != number))
        points = [entry[2] for entry in entries]
        if not points:
            QMessageBox.information(self, "Координаты", "Точки с координатами на выбранной странице не найдены. Выберите страницу схемы, повторите OCR или введите координаты вручную.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Координаты из схемы")
        dialog.resize(720, 230)
        layout = QVBoxLayout(dialog)
        explanation = QLabel("Найденные точки из документов проекта. Выберите начало и конец участка после сверки со схемой. Направление не определяется автоматически.")
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        form = QFormLayout()
        start, end = QComboBox(), QComboBox()
        for combo in (start, end):
            combo.addItem("Выберите точку…", None)
            for point_index, point in enumerate(points):
                source, source_number, _ = entries[point_index]
                flag = " [проверить ось]" if point.warnings else ""
                combo.addItem(f"{point.label}: {point.value}{flag} · {source.name}, стр. {source_number}", point_index)
        form.addRow("Координаты от:", start)
        form.addRow("Координаты до:", end)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)

        def selection_changed():
            valid = start.currentData() is not None and end.currentData() is not None
            buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid)
            evidence = []
            for combo in (start, end):
                if combo.currentData() is not None:
                    evidence.extend(points[combo.currentData()].evidence)
            if evidence:
                self._show_document(evidence[-1].document_id, evidence[-1].page)
                self.viewer.set_evidence([item.bbox for item in evidence if item.bbox])

        start.currentIndexChanged.connect(selection_changed)
        end.currentIndexChanged.connect(selection_changed)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            selected_rows = sorted({i.row() for i in self.rows_table.selectionModel().selectedRows()}) or [index]
            for selected_index in selected_rows:
                self.apply_coordinate_points(selected_index, points[start.currentData()], points[end.currentData()])

    def apply_coordinate_points(self, row_index, start, end):
        """Explicitly assign chosen points; retain the row's primary source."""
        row = self.project.rows[row_index]
        row.coordinates_from, row.coordinates_to = start.value, end.value
        if hasattr(start, "label") and hasattr(end, "label"):
            row.section = f"{start.label} — {end.label}"
        row.evidence.extend([*start.evidence, *end.evidence])
        notes = [*getattr(start, "warnings", []), *getattr(end, "warnings", [])]
        if notes:
            row.evidence.append(Evidence(row.document_id, row.source_page or 1, None, " ".join(notes), "section-proposal"))
        row.reviewed = False
        self._loading = True
        self._populate_rows()
        self.rows_table.selectRow(row_index)
        self._loading = False
        self._mark_dirty()
        self._display_evidence([*start.evidence, *end.evidence], "Координаты выбраны пользователем; строка требует сверки")

    def _issues(self, final=False):
        from .validation import validate_project
        return validate_project(workspace.view(self.project), final=final)

    def show_validation(self, issues=None):
        # QAction.triggered passes a boolean; direct callers may supply export issues.
        if issues is None or isinstance(issues, bool):
            issues = [*self._issues(final=True), *self._source_issues]
        if not issues:
            QMessageBox.information(self, "Проверка", "Формальные проверки пройдены. Отметки ручной сверки установлены пользователем; они не гарантируют отсутствие ошибок в источниках.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Что нужно проверить")
        dialog.resize(780, 500)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"Найдено замечаний: {len(issues)}. Проверенная выгрузка доступна после устранения блокирующих замечаний."))
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText("\n\n".join(f"{'• Блокирует' if issue.blocking else '• Замечание'}: {issue.message}" for issue in issues))
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def save_project(self, *, save_as=False):
        from .storage import save_project
        path = self.project_path
        if path is None or save_as:
            filename, _ = QFileDialog.getSaveFileName(self, "Сохранить проект", str(path or Path(self._settings.value("last_directory", "")) / "rfi_project.json"), "Проект RFI (*.json)")
            if not filename:
                return False
            path = Path(filename)
        try:
            save_project(self.project, path)
            self.project_path = path
            self._dirty = False
            self.setWindowTitle(f"{path.name} · RFI")
            self.statusBar().showMessage(f"Проект сохранён: {path}", 8000)
            return True
        except Exception as exc:
            self._show_problem(f"Не удалось сохранить проект: {exc}")
            return False

    def _can_replace_project(self):
        if not self._dirty:
            return True
        # Projects remain an internal recovery format; users only work with PDF/Excel.
        from .app_paths import user_data_path
        from .storage import save_project
        try:
            save_project(self.project, user_data_path() / "last_session.json")
            self._dirty = False
            return True
        except (OSError,ValueError) as exc:
            self._show_problem(f"Не удалось сохранить рабочие данные автоматически: {exc}")
            return False

    def restore_last_session(self):
        from .app_paths import user_data_path
        path = user_data_path() / "last_session.json"
        if not path.is_file():
            return False
        return self.load_project_path(path)

    def open_project(self):
        from .storage import load_project
        if not self._can_replace_project():
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Открыть проект", self._settings.value("last_directory", ""), "Проект RFI (*.json)")
        if filename:
            self.load_project_path(filename)

    def load_project_path(self, path):
        from .storage import load_project
        try:
            project = load_project(path)
            upgraded=workspace.upgrade(project)
            self.viewer.close_document()
            self.project = project
            from .form_parser import apply_page_sections
            for source in project.documents:
                apply_page_sections(source, project.rows)
            self.project_path = Path(path)
            self._current_document_id = project.active_document_id
            self._expanded_document_id=""
            self._source_evidence = []
            self._source_issues = []
            self._dirty = upgraded
            self.refresh_all()
            from . import __version__
            self.setWindowTitle(f"RFI Desktop {__version__}")
            if project.documents:
                key=project.active_document_id or project.documents[0].id
                self._show_document(key,project.document_states[key].current_page)
            self._validate_loaded_sources()
            self.statusBar().showMessage("Проект открыт. Оригиналы PDF загружаются по сохранённым путям.", 8000)
            return True
        except Exception as exc:
            self._show_problem(f"Не удалось открыть проект: {exc}")
            return False

    def export_excel(self):
        from .export import ExportBlockedError, export_project
        dialog = QDialog(self)
        dialog.setWindowTitle("Экспорт Excel выбранного PDF")
        layout = QVBoxLayout(dialog)
        label = QLabel("Проверенная выгрузка требует сверки реквизитов. Лист «Состав работ» сохраняется с автоматически извлечёнными строками; их проверка в форме не выполняется.")
        label.setWordWrap(True)
        layout.addWidget(label)
        mode = QComboBox()
        mode.addItems(["Черновик — для сверки", "Проверенная выгрузка — после ручной сверки"])
        layout.addWidget(mode)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        draft = mode.currentIndex() == 0
        if not draft and any(issue.blocking for issue in self._issues(final=True)):
            self.show_validation()
            return
        base = "RFI_черновик.xlsx" if draft else "RFI_проверено.xlsx"
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить Excel", str(Path(self._settings.value("last_directory", "")) / base), "Excel (*.xlsx)")
        if not filename:
            return
        try:
            scoped=workspace.view(self.project)
            result = export_project(scoped, filename, draft=draft)
            self.statusBar().showMessage(f"Excel сохранён: {result}", 12000)
            QMessageBox.information(self, "Excel сохранён", f"{'Черновик' if draft else 'Проверенная выгрузка'} сохранён:\n{result}")
        except ExportBlockedError as exc:
            if self.project.active_document_id:workspace.put(self.project,self.project.active_document_id,scoped)
            self._source_issues = [issue for issue in exc.issues if issue.code.startswith("source_")]
            self.refresh_all()
            self._mark_dirty()
            self.show_validation(exc.issues)
        except Exception as exc:
            self._show_problem(f"Не удалось создать Excel: {exc}")

    def _show_problem(self, message):
        QMessageBox.warning(self, "RFI", message)

    def configure_cloud(self):
        from .cloud_config import load_settings,save_settings,DEFAULT_MODEL
        settings=load_settings()
        dialog=QDialog(self);dialog.setWindowTitle('Визуальный анализ схем');dialog.resize(610,350)
        layout=QVBoxLayout(dialog)
        description=QLabel('Выберите анализ на этом компьютере или облачный анализ. Модель рассматривает схемы и повторно читает увеличенные фрагменты. Результаты остаются кандидатами для сверки.')
        description.setWordWrap(True);layout.addWidget(description)
        enabled=QCheckBox('Использовать визуальный анализ при обработке PDF');enabled.setChecked(settings['enabled']);layout.addWidget(enabled)
        form=QFormLayout();model=QComboBox()
        model.addItem('Локально на ПК — Qwen3-VL 4B Instruct (без ключа)','qwen3-vl:4b-instruct')
        model.addItem('Приоритет качества — GPT-6 Astra','gpt-6-astra')
        model.addItem('Баланс скорости и качества — GPT-6.1 Sol','gpt-6.1-sol')
        model.setCurrentIndex(0 if settings.get('provider')=='ollama' else max(1,model.findData(settings['model'])))
        key=QLineEdit();key.setEchoMode(QLineEdit.EchoMode.Password)
        key.setPlaceholderText('Ключ уже сохранён — оставьте поле пустым' if settings['key'] else 'Введите ключ OpenAI API')
        key.textEdited.connect(lambda text:enabled.setChecked(True) if text.strip() else None)
        form.addRow('Режим',model);form.addRow('Ключ API',key);layout.addLayout(form)
        note=QLabel();note.setWordWrap(True);layout.addWidget(note)
        clear=QCheckBox('Удалить сохранённый ключ');layout.addWidget(clear)
        def update_mode():
            local=model.currentData()=='qwen3-vl:4b-instruct'
            key.setEnabled(not local);clear.setEnabled(not local)
            note.setText('Qwen работает на этом ПК. Ключ не нужен, документы в облако не отправляются. Ollama запускается автоматически. На процессоре анализ может занимать значительное время; отмена доступна.' if local else
                         'OpenAI API оплачивается отдельно; изображения передаются в OpenAI. Ключ защищается Windows и на другом ПК вводится заново.')
        model.currentIndexChanged.connect(update_mode);update_mode()
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText('Сохранить')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Отмена')
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        try:
            local=model.currentData()=='qwen3-vl:4b-instruct'
            if not local and enabled.isChecked() and not clear.isChecked() and not (key.text().strip() or settings['key']):
                self._show_problem('Для облачного анализа введите ключ API в настройках.');return
            save_settings(enabled.isChecked() and (local or not clear.isChecked()),model.currentData(),
                          key=None if local else key.text().strip() or None,clear=not local and clear.isChecked(),provider='ollama' if local else 'openai')
            self._start_local_server()
            self._poll_model_status()
            self.statusBar().showMessage('Настройки анализа сохранены. Они применяются при обработке PDF.',10000)
        except (OSError,ValueError):self._show_problem('Не удалось сохранить настройки анализа или защитить ключ в Windows.')

    def _remember_corrections(self,callback,*args):
        try:
            callback(*args)
        except Exception as exc:
            self.statusBar().showMessage(f"Не удалось сохранить исправление в памяти: {exc}",10000)

    def show_correction_memory(self):
        dialog=QDialog(self)
        dialog.setWindowTitle("Память подтвержденных исправлений")
        dialog.resize(1000,550)
        layout=QVBoxLayout(dialog)
        label=QLabel("Здесь хранятся подтвержденные правки. Даты, координаты и количества предлагаются только для того же исходного PDF. Все предложения требуют сверки.")
        label.setWordWrap(True);layout.addWidget(label)
        table=QTableWidget(0,6)
        table.setHorizontalHeaderLabels(["Поле","Распознано","Исправлено","Область применения","Документов","Обновлено"])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(table)
        labels={**FIELD_LABELS,"material":"Материал","unit":"Единица измерения","diameter":"Размер","quantity_detected":"Количество","coordinates_from":"Координаты от","coordinates_to":"Координаты до"}
        def refresh():
            entries=self._memory.entries()
            table.setRowCount(len(entries))
            for row,entry in enumerate(entries):
                from datetime import datetime,timezone,timedelta
                updated=datetime.fromisoformat(entry["updated"]).astimezone(timezone(timedelta(hours=3))).strftime("%d.%m.%Y %H:%M:%S")
                values=[labels.get(entry["field"],field_label(entry["field"])),entry["original"],entry["replacement"],"Повторяющийся текст" if entry["scope"]=="text" else "Тот же PDF",str(entry["examples"]),updated]
                for column,value in enumerate(values):
                    item=QTableWidgetItem(value)
                    item.setData(Qt.ItemDataRole.UserRole,entry["id"])
                    table.setItem(row,column,item)
            if self._memory.error:
                label.setText("Память недоступна: "+self._memory.error)
        def forget():
            indices={index.row() for index in table.selectionModel().selectedRows()}
            if indices and QMessageBox.question(dialog,"Удалить исправления","Удалить выбранные исправления из памяти?",QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
                self._memory.forget([table.item(row,0).data(Qt.ItemDataRole.UserRole) for row in indices]);refresh()
        remove=QPushButton("Удалить выбранные исправления")
        remove.clicked.connect(forget);layout.addWidget(remove)
        close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(dialog.reject);layout.addWidget(close)
        refresh();dialog.exec()

    def closeEvent(self, event):
        if self._thread is not None:
            answer = QMessageBox.question(self, "Идёт обработка", "Отменить обработку и закрыть приложение после остановки?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                self._close_when_finished = True
                self.cancel_extraction()
            event.ignore()
            return
        if not self._can_replace_project():
            event.ignore()
            return
        self._settings.setValue("geometry", self.saveGeometry())
        self.viewer.close_document()
        if hasattr(self,"_local_start_cancel"):self._local_start_cancel.set()
        if hasattr(self,"_model_status_timer"):self._model_status_timer.stop()
        event.accept()


def run_app(project_path: str | None = None) -> int:
    """Small standalone entry point, also usable by the package launcher."""
    import sys
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("RFI Desktop")
    app.setOrganizationName("RFI Desktop")
    window = MainWindow()
    if project_path:
        window.load_project_path(project_path)
    else:
        window.restore_last_session()
    window.show()
    return app.exec()
