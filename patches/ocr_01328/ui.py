from .rfi_rules import (
    _CHECKBOX_DISPLAY_LABELS, _CHECKBOX_FLAG_FIELDS, _CHECKBOX_PDF_REASON,
    collapse_checkbox_candidates, format_checkbox_display, parse_checkbox_display,
)

_flag_to_display_field = {flag: field for field, options in CHECKBOX_REQUISITES.items() for flag, _, _ in options}
_display_card_labels = {}
for _key, _label in _CARD_LABELS.items():
    _display_key = _flag_to_display_field.get(_key, _key)
    _display_card_labels.setdefault(_display_key, _CHECKBOX_DISPLAY_LABELS.get(_display_key, _label))
_CARD_LABELS = _display_card_labels
HEADER_FIELDS.update(_CHECKBOX_DISPLAY_LABELS)


def _migrate_checkbox_fields(project):
    project.candidates = collapse_checkbox_candidates(project.candidates)
    settings = _requisite_settings(project)
    hidden = settings.get('hidden', [])
    for field, options in CHECKBOX_REQUISITES.items():
        flags = {key: value for key, _, value in options}
        saved = {key: project.header.pop(key) for key in flags if key in project.header}
        for key in flags:
            project.header_originals.pop(key, None)
        if flags.keys() <= set(hidden) and field not in hidden:
            hidden.append(field)
            project.header[_REQUISITE_SETTINGS] = json.dumps(settings, ensure_ascii=False)
        if field not in hidden and not project.header.get(field) and any(v in ('0', '1') for v in saved.values()):
            active = {flags[key] for key, value in saved.items() if value == '1'}
            project.header[field] = format_checkbox_display(field, active)


_card_clean_before_checkbox_display = _card_clean


def _card_clean(project):
    _migrate_checkbox_fields(project)
    return _card_clean_before_checkbox_display(project)


def header_layout(project):
    _migrate_checkbox_fields(project)
    hidden = _requisite_settings(project).get('hidden', [])
    for field in CHECKBOX_REQUISITES:
        if field in hidden or field in project.header:
            continue
        choices = [c for c in project.candidates if c.field == field and c.reason == _CHECKBOX_PDF_REASON]
        if len({c.value for c in choices}) == 1:
            project.header[field] = choices[0].value
            for candidate in choices:
                candidate.selected = True
    return _header_layout_before_checkbox_flags(project)


def _add_requisite_row(self, family):
    field = next((key for key, title in _CHECKBOX_DISPLAY_LABELS.items() if title == family), None)
    if field and field in self.project.header and field not in _requisite_settings(self.project).get('hidden', []):
        return
    return _add_row_before_checkbox_flags(self, family)


def _edit_checkbox_display(self, item):
    if not self._loading and item.column() == 1:
        label = self.header_table.item(item.row(), 0)
        key = label.data(Qt.ItemDataRole.UserRole) if label else None
        if key in CHECKBOX_REQUISITES and item.text().strip():
            active = parse_checkbox_display(key, item.text())
            text = self.project.header.get(key, '') if active is None else format_checkbox_display(key, active)
            with QSignalBlocker(self.header_table):
                item.setText(text)
            if active is None:
                self.statusBar().showMessage('Выберите допустимые отметки из формы PDF или перечислите их через запятую.', 6000)
                return
    return _edit_before_checkbox_flags(self, item)


MainWindow._header_changed = _edit_checkbox_display
_payload_before_checkbox_display = MainWindow._nv_payload


def _checkbox_flags_clipboard(self):
    titles, values, unmapped = _payload_before_checkbox_display(self)
    visible = dict(header_layout(self.project))
    flag_values = {}
    for field, options in CHECKBOX_REQUISITES.items():
        active = parse_checkbox_display(field, self.project.header.get(field, '')) if field in visible else None
        flag_values.update((label, '' if active is None else str(int(option in active)))
                           for _, label, option in options)
    return titles, [flag_values.get(title, value) for title, value in zip(titles, values)], unmapped


MainWindow._nv_payload = _checkbox_flags_clipboard
