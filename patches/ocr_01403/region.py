"""Recognize the PDF area selected for a requisite."""

from .extraction import _pdf_rd_code, _pdf_brigade
from .ocr import LocalOCREngine
from .rfi_rules import date_value, short_date_value
from PySide6.QtCore import Signal, Slot


def _read_requisite_region(path, number, bbox, angle):
    with fitz.open(path) as pdf:
        page = pdf[number - 1]
        rect = fitz.Rect(bbox) & page.rect
        if rect.is_empty:
            return ''
        native = page.get_text('text', clip=rect * page.derotation_matrix, sort=True).strip()
        if native and '\ufffd' not in native:
            return native
        scale = min(5, 3500 / max(rect.width, rect.height))
        pixels = page.get_pixmap(matrix=fitz.Matrix(scale, scale).prerotate(angle), clip=rect, alpha=False)
    result = LocalOCREngine().recognize(pixels.tobytes('png'))
    return ' '.join(word.text for word in result.words)


def _requisite_region_value(field, text):
    if re.fullmatch(r'rd_code(?:__\d+)?', field):
        return _pdf_rd_code(text)
    if field == 'brigade':
        return _pdf_brigade(text, allow_bare=True)
    if field == 'inspection_date':
        value = date_value(text)
        if not value and (short := short_date_value(text)):
            value = short[:6] + '20' + short[6:]
        return value or ''
    if field in CHECKBOX_REQUISITES:
        active = parse_checkbox_display(field, text)
        return '' if active is None else format_checkbox_display(field, active)
    return ' '.join(text.split())


class _RequisiteRegionResult(QObject):
    received = Signal(object)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.received.connect(self.apply, Qt.ConnectionType.QueuedConnection)

    @Slot(object)
    def apply(self, result):
        window = self.window
        window._requisite_region_busy = False
        document, number, bbox, field, previous, raw, error = result
        if window._doc() is not document:
            return
        if error:
            window.statusBar().showMessage(error, 9000)
            return
        if window.project.header.get(field, '') != previous:
            window.statusBar().showMessage('Реквизит изменился во время сканирования. Проверьте его значение.', 9000)
            return
        value = _requisite_region_value(field, raw)
        if not value:
            window.statusBar().showMessage('В выбранной области не распознан текст для этого реквизита.', 9000)
            return
        table = window.header_table
        for row in range(table.rowCount()):
            label = table.item(row, 0)
            if label.data(Qt.ItemDataRole.UserRole) != field:
                continue
            item = table.item(row, 1)
            item.setText(value)
            assigned = window.project.header.get(field, '')
            if not assigned:
                return
            candidate = next((c for c in reversed(window.project.candidates)
                              if c.field == field and c.selected and c.value == assigned), None)
            if candidate is not None:
                evidence = Evidence(document.id, number, bbox, raw, 'manual-ocr')
                if evidence not in candidate.evidence:
                    candidate.evidence.append(evidence)
                candidate.reason = 'Текст распознан в выделенной области PDF'
                window._populate_candidates()
            window._mark_dirty()
            window.statusBar().showMessage(f'Реквизит «{label.text()}» заполнен из PDF.', 7000)
            return


def _remember_requisite_region(self, enabled):
    if not enabled:
        return
    label = self.header_table.item(self.header_table.currentRow(), 0)
    self._requisite_region_field = label.data(Qt.ItemDataRole.UserRole) if label else None


def _scan_requisite_region(self):
    if self._thread is not None or self._requisite_region_busy:
        return
    document = self._doc()
    bbox = self._selection_bbox
    field = self._requisite_region_field
    if not document or not bbox or not field:
        self.statusBar().showMessage('Выберите реквизит, затем выделите его область на PDF.', 7000)
        return
    number = self.viewer.page_number
    angle = document.view_rotations.get(str(number), 0)
    previous = self.project.header.get(field, '')
    receiver = self._requisite_region_result
    self._requisite_region_busy = True
    self.statusBar().showMessage('Сканируется выделенная область PDF…')

    def read():
        raw = error = ''
        try:
            raw = _read_requisite_region(document.path, number, bbox, angle)
        except Exception as exc:
            error = f'Не удалось прочитать выделенную область: {exc}'
        try:
            receiver.received.emit((document, number, bbox, field, previous, raw, error))
        except RuntimeError:
            pass

    threading.Thread(target=read, daemon=True).start()


_init_before_requisite_region = MainWindow.__init__
_region_selected_before_scan = MainWindow._region_selected


def _region_selected_for_requisite(self, bbox):
    _region_selected_before_scan(self, bbox)
    self.statusBar().showMessage('Область выделена. Нажмите «Сканировать выделенное».', 7000)


def _init_requisite_region(self, *args, **kwargs):
    _init_before_requisite_region(self, *args, **kwargs)
    self._requisite_region_field = None
    self._requisite_region_busy = False
    self._requisite_region_result = _RequisiteRegionResult(self)
    self.region_button.toggled.connect(lambda enabled: _remember_requisite_region(self, enabled))
    self.attach_button.setText('Сканировать выделенное')


MainWindow.__init__ = _init_requisite_region
MainWindow._region_selected = _region_selected_for_requisite
MainWindow.attach_source = _scan_requisite_region
