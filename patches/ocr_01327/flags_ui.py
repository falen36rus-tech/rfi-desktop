from .rfi_rules import CHECKBOX_REQUISITES

_FLAG_LABELS = {key: label for options in CHECKBOX_REQUISITES.values() for key, label, _ in options}


def _expand_checkbox_columns(columns):
    for key, label in columns:
        if key in CHECKBOX_REQUISITES:
            yield from ((flag, caption) for flag, caption, _ in CHECKBOX_REQUISITES[key])
        else:
            yield key, label


_CARD_LABELS = dict(_expand_checkbox_columns(_CARD_LABELS.items()))
HEADER_FIELDS.update(_FLAG_LABELS)
_CLIPBOARD_COLUMNS = tuple(_expand_checkbox_columns(_CLIPBOARD_COLUMNS))
_CLIPBOARD_FIELDS_BY_LABEL = {label: key for key, label in _CLIPBOARD_COLUMNS}

_header_layout_before_checkbox_flags = header_layout


def header_layout(project):
    header = project.header
    hidden = _requisite_settings(project).get('hidden', [])
    for legacy, options in CHECKBOX_REQUISITES.items():
        old = header.pop(legacy, '')
        accepted_old = old if old in {value for _, _, value in options} else ''
        for key, _, legacy_value in options:
            if key in header or key in hidden:
                continue
            matches = [c for c in project.candidates if c.field == key]
            values = {c.value for c in matches}
            if len(values) == 1:
                header[key] = next(iter(values))
                for candidate in matches:
                    candidate.selected = True
            elif accepted_old:
                header[key] = str(int(accepted_old == legacy_value))
    return _header_layout_before_checkbox_flags(project)


_add_row_before_checkbox_flags = _add_requisite_row


def _add_requisite_row(self, family):
    flag = next((key for key, label in _FLAG_LABELS.items() if label == family), None)
    if flag and flag in self.project.header and flag not in _requisite_settings(self.project).get('hidden', []):
        return
    return _add_row_before_checkbox_flags(self, family)


_edit_before_checkbox_flags = MainWindow._header_changed


def _edit_checkbox_flags(self, item):
    if not self._loading and item.column() == 1:
        label = self.header_table.item(item.row(), 0)
        key = label.data(Qt.ItemDataRole.UserRole) if label else None
        if key in _FLAG_LABELS and item.text().strip() not in {'', '0', '1'}:
            with QSignalBlocker(self.header_table):
                item.setText(self.project.header.get(key, ''))
            self.statusBar().showMessage('Для флага допустимы 0 и 1.', 5000)
            return
    return _edit_before_checkbox_flags(self, item)


MainWindow._header_changed = _edit_checkbox_flags
