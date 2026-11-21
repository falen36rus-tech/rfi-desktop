"""Show only the documents for the selected discipline."""

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

_profile_tree_before_filter = MainWindow._populate_documents
_profile_show_before_filter = MainWindow._show_document
_profile_remove_before_filter = MainWindow.remove_document
_profile_merge_before_filter = MainWindow._merge_reprocessed_document
_profile_busy_before_filter = MainWindow._set_busy
_profile_build_before_filter = MainWindow._build_ui


def _listed_documents(self):
    return [doc for doc in self.project.documents if selected_profile(doc) == self._import_profile]


def _populate_profile_documents(self):
    for doc in self.project.documents:
        if doc.status == 'queued' and not doc.discipline_profile:
            doc.discipline_profile = self._profile_by_path.get(_rfi_profile_key(doc.path)) or selected_profile(doc)
    _profile_tree_before_filter(self)
    visible_ids = {doc.id for doc in _listed_documents(self)}
    for index in range(self.documents_tree.topLevelItemCount()):
        item = self.documents_tree.topLevelItem(index)
        if item.data(0, Qt.ItemDataRole.UserRole)[0] not in visible_ids:
            item.setSelected(False)
            for child in range(item.childCount()):
                item.child(child).setSelected(False)
            item.setHidden(True)
    _sync_discipline_profile(self, None)


def _clear_profile_document(self):
    workspace.store_active(self.project)
    self.project.active_document_id = ''
    self._current_document_id = ''
    draft = DocumentState(supplied_fields_initialized=True, material_fields_version=MATERIAL_FIELDS_VERSION)
    for field in workspace.FIELDS:
        setattr(self.project, field, getattr(draft, field))
    self._source_evidence = []
    self._active_candidate_index = self._selection_bbox = None
    self.source_text.clear()
    self.viewer.close_document()
    self.page_spin.setRange(1, 1)
    self.page_total.setText('/ 0')
    self.page_info.clear()
    self.document_status.setText('Добавьте PDF для этой дисциплины')
    self.attach_button.setEnabled(False)


def _open_profile_selection(self):
    docs = _listed_documents(self)
    active = self._doc()
    if active is None or active not in docs:
        _clear_profile_document(self)
        preferred = self._last_profile_document.get(self._import_profile)
        target = next((doc for doc in docs if doc.id == preferred), docs[0] if docs else None)
        if target:
            state = self.project.document_states.get(target.id)
            self._show_document(target.id, state.current_page if state else 1)
        else:
            self._refresh_document_fields()
    self._refresh_document_tree()
    self._update_state()


def _change_discipline_profile(self, index):
    self._import_profile = self.discipline_profile.itemData(index)
    _open_profile_selection(self)


def _show_profile_document(self, document_id, page=1):
    doc = self._doc(document_id)
    if doc is None or selected_profile(doc) != self._import_profile:
        return
    self._last_profile_document[self._import_profile] = document_id
    return _profile_show_before_filter(self, document_id, page)


def _remove_profile_document(self):
    visible_ids = {doc.id for doc in _listed_documents(self)}
    for item in self.documents_tree.selectedItems():
        if item.data(0, Qt.ItemDataRole.UserRole)[0] not in visible_ids:
            item.setSelected(False)
    _profile_remove_before_filter(self)
    _open_profile_selection(self)


def _merge_profile_document(self, result, document_id):
    initial = self._current_document_id
    page = self.viewer.page_number
    _profile_merge_before_filter(self, result, document_id)
    if initial != document_id or self.viewer.page_number != page:
        current = self._doc(initial) if initial else None
        if current and selected_profile(current) == self._import_profile:
            self._show_document(current.id, page)
        else:
            _open_profile_selection(self)
        self._refresh_document_tree()


def _set_busy_with_stable_profile(self, busy):
    _profile_busy_before_filter(self, busy)
    if busy and isinstance(self._worker, ExtractionWorker) and self._worker.document_id:
        doc = self._doc(self._worker.document_id)
        if doc is not None:
            self._worker.profile_preferences = {_rfi_profile_key(path): selected_profile(doc)
                                                for path in self._worker.paths}


def _civil_reference_directory():
    root = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path.cwd()
    if root.parent.name.startswith('release_') and (root.parent.parent / 'reference').is_dir():
        root = root.parent.parent
    return root / 'civil_reference'


def _open_civil_reference(self):
    folder = _civil_reference_directory()
    try:
        folder.mkdir(exist_ok=True)
    except OSError as error:
        self._show_problem(str(error))
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def _build_filtered_profiles(self):
    self._last_profile_document = {}
    _profile_build_before_filter(self)
    self.discipline_profile.setToolTip('Показывает документы выбранной дисциплины. Новые PDF добавляются в этот список.')
    self.civil_reference_action = QAction('Справочники общестроя', self)
    self.civil_reference_action.triggered.connect(lambda: _open_civil_reference(self))
    toolbar = self.findChildren(QToolBar)[0]
    self.network_reference_action = next((action for action in toolbar.actions()
                                          if action.text() == 'Справочники и шаблон буфера'), None)
    toolbar.addAction(self.civil_reference_action)
    self.civil_reference_action.setVisible(False)


_sync_discipline_before_filter = _sync_discipline_profile


def _sync_discipline_profile(self, doc):
    _sync_discipline_before_filter(self, None)
    if hasattr(self, 'civil_reference_action'):
        self.civil_reference_action.setVisible(self._import_profile == CIVIL)
        if self.network_reference_action is not None:
            self.network_reference_action.setVisible(self._import_profile != CIVIL)


MainWindow._build_ui = _build_filtered_profiles
MainWindow._change_discipline_profile = _change_discipline_profile
MainWindow._populate_documents = _populate_profile_documents
MainWindow._show_document = _show_profile_document
MainWindow.remove_document = _remove_profile_document
MainWindow._merge_reprocessed_document = _merge_profile_document
MainWindow._set_busy = _set_busy_with_stable_profile
