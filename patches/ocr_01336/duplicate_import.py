"""Ask before replacing an already imported PDF."""

from .ocr import file_sha256
from collections import deque


_import_before_duplicate_check = MainWindow.import_paths
_finished_before_duplicate_scan = MainWindow._thread_finished
_merge_before_duplicate_scan = MainWindow._merge_reprocessed_document


def _confirm_duplicate_pdf(self, doc):
    message = QMessageBox(self)
    message.setWindowTitle('Документ уже загружен')
    status = {
        'ready': 'Документ уже просканирован, данные извлечены.',
        'reviewed': 'Документ уже просканирован, данные извлечены.',
        'partial': 'Документ уже загружен и обработан частично.',
        'processing': 'Документ сейчас сканируется.',
        'queued': 'Документ уже в очереди на сканирование.',
    }.get(doc.status, 'Документ уже есть в списке.')
    message.setText(f'{doc.name}\n{status}')
    skip = message.addButton('Пропустить', QMessageBox.ButtonRole.RejectRole)
    message.setDefaultButton(skip)
    repeat = None
    if doc.status not in {'queued', 'processing'}:
        message.setInformativeText('При повторном сканировании прежние значения будут заменены новыми в той же строке списка.')
        repeat = message.addButton('Просканировать снова', QMessageBox.ButtonRole.AcceptRole)
    message.exec()
    return repeat is not None and message.clickedButton() == repeat


def _import_with_duplicate_check(self, paths, *, force_ocr=False):
    from .validation import select_pdf_source

    documents = self.project.documents
    by_path = {str(Path(doc.path)).casefold(): doc for doc in documents}
    self._pending_pdf_digests = {
        key: digest for key, digest in self._pending_pdf_digests.items()
        if key in by_path and not by_path[key].sha256
    }
    by_hash = {}
    for doc in documents:
        digest = doc.sha256 or self._pending_pdf_digests.get(str(Path(doc.path)).casefold())
        if digest:
            by_hash.setdefault(digest, doc)
    fresh, failed = [], []
    seen_paths, seen_hashes, prompted = set(), set(), set()
    for raw_path in paths:
        try:
            path = select_pdf_source(str(raw_path))
            key = str(path).casefold()
            if key in seen_paths:
                continue
            seen_paths.add(key)
            doc = by_path.get(key)
            if doc is None:
                digest = file_sha256(path)
                doc = by_hash.get(digest)
                if doc is None:
                    if digest not in seen_hashes:
                        seen_hashes.add(digest)
                        fresh.append(str(path))
                        self._pending_pdf_digests[key] = digest
                    continue
        except (OSError, ValueError) as error:
            failed.append(f'{Path(raw_path).name}: {error}')
            continue

        if doc.id not in prompted and not any(queued_id == doc.id for queued_id, _ in self._duplicate_scans):
            prompted.add(doc.id)
            if _confirm_duplicate_pdf(self, doc):
                self._duplicate_scans.append((doc.id, str(path)))

    if fresh:
        _import_before_duplicate_check(self, fresh, force_ocr=force_ocr)
    if failed:
        self._show_problem('Не удалось добавить PDF:\n' + '\n'.join(failed))
    _start_duplicate_scan(self)


def _start_duplicate_scan(self):
    while self._thread is None and self._duplicate_scans and not self._close_when_finished:
        document_id, path = self._duplicate_scans.popleft()
        doc = self._doc(document_id)
        if doc is None:
            continue
        self._duplicate_scan_active = (document_id, doc.status)
        self._reprocess_document_id = document_id
        self._pending_paths = [path]
        doc.status = 'processing'
        self._refresh_document_tree()
        self._launch_extraction([path], force_ocr=True, document_id=document_id)


def _replace_duplicate_scan(self, result, document_id):
    active = self._duplicate_scan_active
    if active is None or active[0] != document_id:
        return _merge_before_duplicate_scan(self, result, document_id)

    old = self._doc(document_id)
    if old is None or not result.documents:
        return
    incoming = result.documents[0]
    if incoming.status not in {'ready', 'partial'} or incoming.cancelled or not incoming.pages:
        return

    self._duplicate_scan_active = None
    incoming.id = document_id
    incoming.view_rotations = dict(old.view_rotations)
    result.supplied_fields_initialized = True
    result.material_fields_version = MATERIAL_FIELDS_VERSION
    self.project.documents = [incoming if doc.id == document_id else doc for doc in self.project.documents]
    workspace.put(self.project, document_id, result)
    self._requisite_deletions.pop(document_id, None)
    getattr(self, '_viewed_document_ids', set()).discard(document_id)
    if self.project.active_document_id == document_id:
        self.viewer.close_document()
        self._show_document(document_id, 1)
    self.refresh_all()
    self._mark_dirty()
    self.progress_label.setText('PDF и его реквизиты заменены результатом повторного сканирования.')


def _finish_duplicate_scan(self):
    active = self._duplicate_scan_active
    cancelled = bool(self._cancel_event and self._cancel_event.is_set())
    if active is not None:
        document_id, status = active
        self._duplicate_scan_active = None
        doc = self._doc(document_id)
        if doc is not None:
            doc.status = status
            self._refresh_document_tree()
            self.progress_label.setText('Предыдущий PDF и его значения сохранены.')
    if cancelled:
        self._duplicate_scans.clear()
    _finished_before_duplicate_scan(self)
    _start_duplicate_scan(self)


_init_before_duplicate_scan = MainWindow.__init__


def _init_duplicate_scan(self, *args, **kwargs):
    self._duplicate_scans = deque()
    self._duplicate_scan_active = None
    self._pending_pdf_digests = {}
    _init_before_duplicate_scan(self, *args, **kwargs)


MainWindow.__init__ = _init_duplicate_scan
MainWindow.import_paths = _import_with_duplicate_check
MainWindow._thread_finished = _finish_duplicate_scan
MainWindow._merge_reprocessed_document = _replace_duplicate_scan

