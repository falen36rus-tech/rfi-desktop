"""Discipline selector and civil works requisites."""

from .civil import CIVIL, NETWORKS, CIVIL_CARD, CIVIL_FIELDS, civil_field, selected_profile
from .extraction import _rfi_profile_key, _rfi_profile_preferences

_PROFILE_LABELS = {NETWORKS: 'Инженерные сети', CIVIL: 'Общестроительные работы'}
HEADER_FIELDS.update(CIVIL_FIELDS)


class ExtractionWorker(ExtractionWorker):
    profile_preferences = None

    @Slot()
    def run(self):
        token = _rfi_profile_preferences.set(self.profile_preferences)
        try:
            super().run()
        finally:
            _rfi_profile_preferences.reset(token)


class _ManualPageWorker(_ManualPageWorker):
    profile_preference = NETWORKS

    @Slot()
    def run(self):
        token = _rfi_profile_preferences.set({None: self.profile_preference})
        try:
            super().run()
        finally:
            _rfi_profile_preferences.reset(token)


_set_busy_before_civil = MainWindow._set_busy


def _set_busy_with_profile(self, busy):
    if busy and isinstance(self._worker, ExtractionWorker):
        preferences = {}
        for path in self._worker.paths:
            key = _rfi_profile_key(path)
            preferences[key] = self._profile_by_path.get(key, self._import_profile)
        self._worker.profile_preferences = preferences
    elif busy and isinstance(self._worker, _ManualPageWorker):
        doc = self._doc(self._manual_scan_target[0])
        if doc:
            self._worker.profile_preference = selected_profile(doc)
    return _set_busy_before_civil(self, busy)


def _civil_project(project):
    if not project.active_document_id:
        return False
    return any(doc.id == project.active_document_id and selected_profile(doc) == CIVIL for doc in project.documents)


_build_ui_before_civil = MainWindow._build_ui


def _build_ui_with_profiles(self):
    self._profile_by_path = {}
    self._import_profile = NETWORKS
    _build_ui_before_civil(self)
    self.control_kind = QComboBox(self)
    self.control_kind.addItem('Приёмочный контроль (ЗНИ)')
    self.discipline_profile = QComboBox(self)
    for key, label in _PROFILE_LABELS.items():
        self.discipline_profile.addItem(label, key)
    self.discipline_profile.setToolTip('Дисциплина открытого PDF и выбор дисциплины для новых документов.')
    self.discipline_profile.currentIndexChanged.connect(self._change_discipline_profile)
    profiles = QHBoxLayout()
    profiles.setSpacing(8)
    profiles.addWidget(QLabel('Вид контроля'))
    profiles.addWidget(self.control_kind)
    profiles.addWidget(QLabel('Дисциплина'))
    profiles.addWidget(self.discipline_profile)
    profiles.addStretch()
    self.centralWidget().layout().insertLayout(1, profiles)


def _change_discipline_profile(self, index):
    profile = self.discipline_profile.itemData(index)
    self._import_profile = profile
    active = self._doc()
    if active and selected_profile(active) != profile:
        target = next((doc for doc in self.project.documents if selected_profile(doc) == profile), None)
        if target:
            state = self.project.document_states.get(target.id)
            self._show_document(target.id, state.current_page if state else 1)
            self._refresh_document_tree()
        else:
            self.statusBar().showMessage('Выбранная дисциплина будет применена к новым PDF без определяемой дисциплины.', 7000)


def _sync_discipline_profile(self, doc):
    profile = selected_profile(doc) if doc else self._import_profile
    if hasattr(self, 'prepare_1c_action'):
        self.prepare_1c_action.setVisible(profile != CIVIL)
    with QSignalBlocker(self.discipline_profile):
        self.discipline_profile.setCurrentIndex(self.discipline_profile.findData(profile))


_show_document_before_profile = MainWindow._show_document


def _show_document_with_profile(self, document_id, page=1):
    value = _show_document_before_profile(self, document_id, page)
    _sync_discipline_profile(self, self._doc())
    return value


_import_before_profile = MainWindow.import_paths


def _import_with_profile(self, paths, *, force_ocr=False):
    paths = list(paths)
    from .validation import select_pdf_source
    for path in paths:
        try:
            key = _rfi_profile_key(select_pdf_source(str(path)))
        except (OSError, ValueError):
            continue
        if not any(_rfi_profile_key(doc.path) == key for doc in self.project.documents):
            self._profile_by_path[key] = self._import_profile
    return _import_before_profile(self, paths, force_ocr=force_ocr)


_refresh_before_profile = MainWindow._refresh_document_fields


def _refresh_with_profile(self):
    value = _refresh_before_profile(self)
    _sync_discipline_profile(self, self._doc())
    return value


_card_field_before_civil = _card_field


def _card_field(key):
    return key in CIVIL_FIELDS or _card_field_before_civil(key)


_rows_before_civil = _all_requisite_rows
_layout_before_civil = header_layout


def _all_requisite_rows(project):
    if not _civil_project(project):
        return _rows_before_civil(project)
    labels = {**_CARD_LABELS, **CIVIL_FIELDS}
    drawing_keys = sorted(
        {key for key in [*project.header, *(c.field for c in project.candidates)]
         if re.fullmatch(r'rd_code__\d+', key)}, key=lambda key: int(key.split('__')[-1]),
    )
    rows = [(key, labels[key]) for key in CIVIL_CARD]
    at = CIVIL_CARD.index('rd_code') + 1
    rows[at:at] = [(key, 'Шифр РД ' + key.split('__')[-1]) for key in drawing_keys]
    families = {labels[key] for key in CIVIL_CARD}
    rows.extend((key, label) for key, label in _requisite_settings(project).get('custom', {}).items()
                if _requisite_family(label) in families)
    return rows


def header_layout(project):
    if not _civil_project(project):
        return _layout_before_civil(project)
    hidden = set(_requisite_settings(project).get('hidden', []))
    return [(key, label) for key, label in _all_requisite_rows(project) if key not in hidden]


_lookup_before_civil = MainWindow._nv_lookup


def _lookup_by_profile(self, document_id, number, attempt=0):
    doc = self._doc(document_id)
    if doc is None or selected_profile(doc) != CIVIL:
        return _lookup_before_civil(self, document_id, number, attempt)
    scoped = workspace.view(self.project, document_id)
    if scoped.header.get('rfi_number') != number:
        return
    hidden = _requisite_settings(scoped).get('hidden', [])
    if 'short_code' not in hidden:
        scoped.header['short_code'] = _card_short_code(number)
    workspace.put(self.project, document_id, scoped)
    if self.project.active_document_id == document_id:
        self._refresh_document_fields()
    self._mark_dirty()


_copy_before_civil = MainWindow.copy_nvk_buffer


def _copy_by_profile(self):
    if not _civil_project(self.project):
        return _copy_before_civil(self)
    values = [' '.join(str(self.project.header.get(key, '')).split()) for key, _ in header_layout(self.project)
              if key in self.project.header]
    if not any(values):
        self.statusBar().showMessage('Сначала примите или заполните реквизиты.', 5000)
        return False
    QApplication.clipboard().setText('\t'.join(values))
    self.statusBar().showMessage('Реквизиты общестроительного RFI скопированы.', 5000)
    return True


MainWindow._build_ui = _build_ui_with_profiles
MainWindow._change_discipline_profile = _change_discipline_profile
MainWindow._set_busy = _set_busy_with_profile
MainWindow._show_document = _show_document_with_profile
MainWindow.import_paths = _import_with_profile
MainWindow._refresh_document_fields = _refresh_with_profile
MainWindow._nv_lookup = _lookup_by_profile
MainWindow.copy_nvk_buffer = _copy_by_profile
