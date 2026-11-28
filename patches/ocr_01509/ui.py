"""Keep section requisites and candidate source navigation independent."""

from .extraction import _VERIFIED_DRAWING_SECTION
from .scheme_coordinates import is_retired_coordinate

_COORDINATE_LABELS = {'Координаты от', 'Координаты до', 'Координаты от и до'}


def _common_coordinates(row, project, values):
    # The common RFI workbook no longer proposes sections or coordinates.
    # Use the drawing candidates or scan the required PDF area into the card.
    return None


def _card_coordinate_layout(project):
    fields = set(project.header) | {candidate.field for candidate in project.candidates}
    slots = {1} | {int(match[1] or 1) for field in fields
                   if (match := _SECTION_REQUISITE_PATTERN.fullmatch(field))}
    hidden = set(_requisite_settings(project).get('hidden', []))
    verified = {}
    for candidate in project.candidates:
        if candidate.reason == _VERIFIED_DRAWING_SECTION and candidate.needs_review:
            verified.setdefault(candidate.field, {}).setdefault(candidate.value, candidate)
    rows = []
    for slot in sorted(slots):
        suffix = f' {slot}' if slot > 1 else ''
        keys = _section_keys(slot)
        options = [verified.get(key, {}) for key in keys]
        if all(len(side) == 1 for side in options):
            pair = [next(iter(side.values())) for side in options]
            if all(key not in hidden and project.header.get(key, '') in ('', candidate.value)
                   for key, candidate in zip(keys, pair)):
                for key, candidate in zip(keys, pair):
                    if not project.header.get(key):
                        project.header[key] = candidate.value
                        project.header_originals[key] = candidate.value
                        candidate.selected = True
                        candidate.needs_review = False
        for key, label in zip(keys, _SECTION_REQUISITE_LABELS.values()):
            if project.header.get('rfi_number') and key not in hidden:
                project.header.setdefault(key, '')
            rows.append((key, label + suffix))
    return rows


_rows_before_retiring_coordinates = _all_requisite_rows


def _all_requisite_rows(project):
    return [(key, label) for key, label in _rows_before_retiring_coordinates(project)
            if not is_retired_coordinate(key) and _requisite_family(label) not in _COORDINATE_LABELS]


_populate_before_retiring_coordinates = MainWindow._populate_candidates


def _populate_section_candidates(self):
    custom = _requisite_settings(self.project).get('custom', {})
    retired = {key for key, label in custom.items() if _requisite_family(label) in _COORDINATE_LABELS}
    self.project.candidates[:] = [c for c in self.project.candidates
                                  if not is_retired_coordinate(c.field) and c.field not in retired]
    return _populate_before_retiring_coordinates(self)


def _clear_requisite_source(self):
    if self._loading:
        return
    with QSignalBlocker(self.candidates_table):
        self.candidates_table.selectionModel().clear()
    self._active_candidate_index = None
    if self._source_evidence:
        self.viewer.set_evidence([])
    self._source_evidence = []
    self.source_text.clear()
    self.goto_source_button.setEnabled(False)


def _requisite_clicked(self, row, column):
    table = self.header_table
    modifiers = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    if self._loading or QApplication.keyboardModifiers() & modifiers or len(table.selectedItems()) > table.columnCount():
        return
    _clear_requisite_source(self)
    value = table.item(row, 1)
    if column == 0 and value and value.text():
        QApplication.clipboard().setText(value.text())


_payload_before_retiring_coordinates = MainWindow._nv_payload


def _payload_with_section_names(self):
    # Keep the established column builders and the Excel spelling lookup.
    # Earlier builders still expect both legacy column names internally.
    titles, values, unmapped = _payload_before_retiring_coordinates(self)
    columns = [(title, value) for title, value in zip(titles, values) if title not in _COORDINATE_LABELS]
    return [title for title, _ in columns], [value for _, value in columns], unmapped


def _nv_section_rows(titles, values):
    columns = [titles.index(label) for label in _SECTION_REQUISITE_LABELS.values()]
    sections = [values[column].split('\n') for column in columns]
    for endpoints in zip_longest(*sections, fillvalue=''):
        row = list(values)
        for column, value in zip(columns, endpoints):
            row[column] = value
        yield row


MainWindow._populate_candidates = _populate_section_candidates
MainWindow._header_selected = _clear_requisite_source
MainWindow._nv_payload = _payload_with_section_names
