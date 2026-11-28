"""Keep section requisites and candidate source navigation independent."""

from .extraction import _DRAWING_COORDINATES, _RFI_VOLUME_FIELD, _RFI_VOLUME_LABEL, _VERIFIED_DRAWING_SECTION
from .scheme_coordinates import is_retired_coordinate

_CLIPBOARD_SECTION_COLUMNS += ((_RFI_VOLUME_FIELD, _RFI_VOLUME_LABEL),)
_CLIPBOARD_COLUMNS = (*_CLIPBOARD_COLUMNS, (_RFI_VOLUME_FIELD, _RFI_VOLUME_LABEL))
_CLIPBOARD_FIELDS_BY_LABEL[_RFI_VOLUME_LABEL] = _RFI_VOLUME_FIELD
HEADER_FIELDS[_RFI_VOLUME_FIELD] = _RFI_VOLUME_LABEL
HEADER_FIELDS.update(_DRAWING_COORDINATES)

_COORDINATE_LABELS = {'Координаты от', 'Координаты до', 'Координаты от и до'}


def _common_coordinates(row, project, values):
    # The common RFI workbook no longer proposes sections or coordinates.
    # Use the drawing candidates or scan the required PDF area into the card.
    return None


def _use_scanned_requisite(project, key, candidate):
    project.header[key] = candidate.value
    project.header_originals[key] = candidate.value
    candidate.selected = True
    candidate.needs_review = False


_card_field_before_volumes = _card_field


def _card_field(key):
    return key.split('__', 1)[0] in {_RFI_VOLUME_FIELD, *_DRAWING_COORDINATES} or _card_field_before_volumes(key)

def _card_coordinate_layout(project):
    fields = set(project.header) | {candidate.field for candidate in project.candidates}
    slots = {1} | {int(match[1] or 1) for field in fields
                   if (match := _SECTION_REQUISITE_PATTERN.fullmatch(field))}
    for field in fields:
        base, _, suffix = field.partition('__')
        if suffix.isdecimal() and base in {_RFI_VOLUME_FIELD, *_DRAWING_COORDINATES}:
            slots.add(int(suffix))
    hidden = set(_requisite_settings(project).get('hidden', []))
    verified = {}
    volumes = {}
    measurements = {}
    for candidate in project.candidates:
        if candidate.reason == _VERIFIED_DRAWING_SECTION and (candidate.needs_review or candidate.selected):
            source = candidate.original_value or candidate.value
            verified.setdefault(candidate.field, {}).setdefault(source, candidate)
        if candidate.field.split('__', 1)[0] == _RFI_VOLUME_FIELD and candidate.needs_review:
            volumes.setdefault(candidate.field, {}).setdefault(candidate.value, candidate)
        if candidate.field.split('__', 1)[0] in _DRAWING_COORDINATES:
            measurements.setdefault(candidate.field, {}).setdefault(candidate.value, candidate)
    rows = []
    for slot in sorted(slots):
        suffix = f' {slot}' if slot > 1 else ''
        keys = _section_keys(slot)
        options = [verified.get(key, {}) for key in keys]
        verified_pair = False
        if all(len(side) == 1 for side in options):
            pair = [next(iter(side.values())) for side in options]
            verified_pair = all(
                key not in hidden and (
                    not project.header.get(key) or candidate.selected and
                    _section_node(project.header[key]) == _section_node(candidate.original_value or candidate.value)
                ) for key, candidate in zip(keys, pair)
            )
            if verified_pair:
                for key, candidate in zip(keys, pair):
                    if candidate.original_value:
                        candidate.value = candidate.original_value
                    _use_scanned_requisite(project, key, candidate)
        slot_suffix = f'__{slot}' if slot > 1 else ''
        for key, label in zip(keys, _SECTION_REQUISITE_LABELS.values()):
            if project.header.get('rfi_number') and key not in hidden and (slot == 1 or key in fields):
                project.header.setdefault(key, '')
            rows.append((key, label + suffix))
        for base, label in _DRAWING_COORDINATES.items():
            key = base + slot_suffix
            options = measurements.get(key, {})
            if key not in hidden and not project.header.get(key) and len(options) == 1:
                measurement = next(iter(options.values()))
                project.header[key] = measurement.value
                project.header_originals[key] = measurement.value
            if key in fields:
                rows.append((key, label + suffix))
        volume_key = _RFI_VOLUME_FIELD + slot_suffix
        amounts = volumes.get(volume_key, {})
        if len(amounts) == 1 and volume_key not in hidden and not project.header.get(volume_key):
            _use_scanned_requisite(project, volume_key, next(iter(amounts.values())))
        rows.append((volume_key, _RFI_VOLUME_LABEL + suffix))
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
    # Historical clipboard formatters can substitute a script lookalike.
    # Keep the exact Excel spelling for auto-accepted pairs.
    for field, title in _SECTION_REQUISITE_LABELS.items():
        exact = defaultdict(set)
        for candidate in self.project.candidates:
            if (candidate.selected and candidate.reason == _VERIFIED_DRAWING_SECTION
                    and candidate.field.split('__', 1)[0] == field
                    and candidate.value == self.project.header.get(candidate.field)):
                exact[_section_node(candidate.value)].add(candidate.original_value or candidate.value)
        column = titles.index(title)
        parts = values[column].split('\n')
        for index, part in enumerate(parts):
            preferred = exact[_section_node(part)] if part else set()
            if len(preferred) == 1:
                parts[index] = next(iter(preferred))
        values[column] = '\n'.join(parts)
    columns = [(title, value) for title, value in zip(titles, values) if title not in _COORDINATE_LABELS]
    return [title for title, _ in columns], [value for _, value in columns], unmapped


def _nv_section_rows(titles, values):
    columns = [titles.index(label) for label in (*_SECTION_REQUISITE_LABELS.values(), _RFI_VOLUME_LABEL)]
    sections = [values[column].split('\n') for column in columns]
    for endpoints in zip_longest(*sections, fillvalue=''):
        row = list(values)
        for column, value in zip(columns, endpoints):
            row[column] = value
        yield row


MainWindow._populate_candidates = _populate_section_candidates
MainWindow._header_selected = _clear_requisite_source
MainWindow._nv_payload = _payload_with_section_names
