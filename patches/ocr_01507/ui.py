"""Ready documents and combined clipboard rows within the selected discipline."""

from copy import deepcopy

_all_rows_before_short_code_hidden = _all_requisite_rows
_layout_before_short_code_hidden = header_layout
_payload_before_hidden_short_code = MainWindow._nv_payload
_show_before_buffer_ready = MainWindow._show_document
_update_before_buffer_ready = MainWindow._update_state
_build_before_buffer_ready = MainWindow._build_ui
_paint_before_buffer_ready = _paint_document_statuses


def _all_requisite_rows(project):
    return [(key, label) for key, label in _all_rows_before_short_code_hidden(project) if key != 'short_code']


def header_layout(project):
    return [(key, label) for key, label in _layout_before_short_code_hidden(project) if key != 'short_code']


def _payload_with_hidden_short_code(self):
    titles, values, unmapped = _payload_before_hidden_short_code(self)
    if 'Короткий код' in titles:
        values[titles.index('Короткий код')] = _card_short_code(self.project.header.get('rfi_number', ''))
    return titles, values, unmapped


class _ClipboardDocument:
    def __init__(self, owner, project):
        self.owner = owner
        self.project = project

    def __getattr__(self, key):
        return getattr(self.owner, key)


def _clipboard_project(self, document_id):
    scoped = workspace.view(self.project, document_id)
    project = deepcopy(scoped, {id(doc): doc for doc in scoped.documents})
    project.active_document_id = document_id
    return project


def _is_ready_document(self, doc):
    if doc.status not in {'ready', 'partial', 'reviewed'} or self._buffer_seen.get(doc.id) is not doc:
        return False
    project = _clipboard_project(self, doc.id)
    rows = [(key, label) for key, label in header_layout(project) if key in project.header]
    return bool(rows) and all(str(project.header[key]).strip() for key, _ in rows)


def _civil_clipboard_values(project):
    rows = [(key, label) for key, label in header_layout(project) if key in project.header]
    # A hidden short code always follows the full RFI in the civil buffer.
    position = next((i + 1 for i, (key, _) in enumerate(rows) if key == 'rfi_number'), len(rows))
    rows.insert(position, ('short_code', 'Короткий код'))
    values = {key: str(project.header.get(key, '')) for key, _ in rows}
    values['short_code'] = _card_short_code(project.header.get('rfi_number', ''))
    return rows, values


def _document_clipboard_rows(self, project):
    if _civil_project(project):
        columns, values = _civil_clipboard_values(project)
        return columns, [[values[key] for key, _ in columns]]
    proxy = _ClipboardDocument(self, project)
    titles, values, unmapped = MainWindow._nv_payload(proxy)
    if unmapped:
        raise ValueError('Неизвестные реквизиты в шаблоне буфера: ' + ', '.join(unmapped))
    return list(zip(titles, titles)), list(_nv_section_rows(titles, values))


def _write_clipboard_rows(rows):
    clean = [[re.sub(r'[\t\r\n\u0085\u2028\u2029]+', ' ', str(value)) for value in row] for row in rows]
    mime = QMimeData()
    mime.setText('\r\n'.join('\t'.join(row) for row in clean))
    html = []
    for row in clean:
        cells = ''.join("<td style=\"mso-number-format:'\\@'\">" + _nv_html.escape(value) + '</td>' for value in row)
        html.append('<tr>' + cells + '</tr>')
    mime.setHtml('<html><body><table>' + ''.join(html) + '</table></body></html>')
    QApplication.clipboard().setMimeData(mime)


def _copy_current_document(self):
    doc = self._doc()
    if doc is None:
        self.statusBar().showMessage('Сначала выберите документ.', 5000)
        return False
    try:
        _, rows = _document_clipboard_rows(self, _clipboard_project(self, doc.id))
        _write_clipboard_rows(rows)
    except (OSError, ValueError, KeyError, IndexError) as error:
        self._show_problem('Не удалось подготовить буфер: ' + str(error))
        return False
    self.statusBar().showMessage(f'Скопировано строк RFI: {len(rows)}', 7000)
    return True


def _copy_ready_documents(self):
    documents = [doc for doc in _listed_documents(self) if _is_ready_document(self, doc)]
    if not documents:
        self.statusBar().showMessage('В выбранной дисциплине пока нет готовых документов.', 7000)
        return False
    try:
        blocks = [_document_clipboard_rows(self, _clipboard_project(self, doc.id)) for doc in documents]
        if self._import_profile == CIVIL:
            # Different documents may have different sets of visible fields.
            # Align them by field ID so deleted fields never shift later values.
            columns = {}
            for layout, _ in blocks:
                columns.update(layout)
            def column_order(key):
                base, _, suffix = key.partition('__')
                rank = CIVIL_CARD.index(base) if base in CIVIL_CARD else len(CIVIL_CARD)
                return rank, int(suffix) if suffix.isdigit() else 1, key
            keys = sorted(columns, key=column_order)
            rows = []
            for layout, records in blocks:
                for record in records:
                    values = dict(zip((key for key, _ in layout), record))
                    rows.append([values.get(key, '') for key in keys])
        else:
            layouts = [layout for layout, _ in blocks]
            if any(layout != layouts[0] for layout in layouts[1:]):
                raise ValueError('Порядок колонок документов различается.')
            rows = [row for _, records in blocks for row in records]
        _write_clipboard_rows(rows)
    except (OSError, ValueError, KeyError, IndexError) as error:
        self._show_problem('Не удалось скопировать готовые документы: ' + str(error))
        return False
    self.statusBar().showMessage(f'Скопировано готовых документов: {len(documents)}, строк: {len(rows)}.', 9000)
    return True


def _paint_document_statuses(self):
    _paint_before_buffer_ready(self)
    if not hasattr(self, '_buffer_seen'):
        return
    documents = {doc.id: doc for doc in self.project.documents}
    for index in range(self.documents_tree.topLevelItemCount()):
        item = self.documents_tree.topLevelItem(index)
        doc = documents.get(item.data(0, Qt.ItemDataRole.UserRole)[0])
        if doc is None:
            continue
        if not _is_ready_document(self, doc):
            if '\nГотов · ' in item.text(0):
                label = STATUS_LABELS.get(doc.status, doc.status)
                item.setText(0, f'{doc.name or Path(doc.path).name}\n{label} · {doc.page_count} стр.')
                item.setBackground(0, QBrush(QColor('#ffffff')))
                item.setToolTip(0, f'{doc.path}\n{label}')
            continue
        item.setText(0, f'{doc.name or Path(doc.path).name}\nГотов · {doc.page_count} стр.')
        item.setBackground(0, QBrush(QColor('#dcefe4')))
        item.setToolTip(0, f'{doc.path}\nГотов — все видимые реквизиты заполнены')


def _update_buffer_ready(self):
    _update_before_buffer_ready(self)
    if not hasattr(self, '_copy_ready_button'):
        return
    _paint_document_statuses(self)
    self._copy_ready_button.setEnabled(any(_is_ready_document(self, doc) for doc in _listed_documents(self)))
    doc = self._doc()
    if doc:
        lines = self.document_status.text().split('\n')
        if _is_ready_document(self, doc):
            lines[0] = 'Готов'
        elif lines[0] == 'Готов':
            lines[0] = STATUS_LABELS.get(doc.status, doc.status)
        self.document_status.setText('\n'.join(lines))


def _show_document_for_buffer(self, document_id, page=1):
    result = _show_before_buffer_ready(self, document_id, page)
    doc = self._doc()
    if doc and doc.id == document_id and self.viewer.document_path == doc.path:
        self._buffer_seen[doc.id] = doc
        self._update_state()
    return result


def _build_with_ready_copy(self):
    self._buffer_seen = {}
    _build_before_buffer_ready(self)
    self._copy_ready_button = QPushButton('Копировать готовые в буфер', self)
    self._copy_ready_button.setToolTip('Скопировать все документы со статусом «Готов» в выбранной дисциплине.')
    self._copy_ready_button.clicked.connect(lambda: _copy_ready_documents(self))
    layout = self.force_ocr_button.parentWidget().layout()
    layout.insertWidget(layout.indexOf(self.force_ocr_button), self._copy_ready_button)
    self._copy_ready_button.setEnabled(False)


MainWindow._nv_payload = _payload_with_hidden_short_code
MainWindow.copy_nvk_buffer = _copy_current_document
MainWindow._show_document = _show_document_for_buffer
MainWindow._update_state = _update_buffer_ready
MainWindow._build_ui = _build_with_ready_copy
