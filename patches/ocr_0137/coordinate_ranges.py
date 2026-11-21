"""One editable row per endpoint pair; retain endpoints for parsing and links."""
HEADER_FIELDS['coordinate_range'] = 'Координаты от и до'
_range_previous_card_field = _card_field
def _card_field(key):
    return _range_previous_card_field(key) or bool(re.fullmatch(r'coordinate_range(?:__\d+){0,2}', key))


def _range_keys(key):
    match = re.fullmatch(r'coordinate_range((?:__\d+){0,2})', key)
    if match:
        return tuple('section_coordinate_' + direction + match[1] for direction in ('from', 'to'))
    return None


def _range_for_source(key):
    match = _card_coordinate(key)
    if match:
        suffix = (f'__{match[3]}' if match[3] else '') + (f'__{match[4]}' if match[4] else '')
        return 'coordinate_range' + suffix
    return None


_range_previous_coordinate_layout = _card_coordinate_layout
def _card_coordinate_layout(project):
    endpoints = _range_previous_coordinate_layout(project)
    groups = {}
    for key, label in endpoints:
        match = _card_coordinate(key)
        target = _range_for_source(key)
        groups.setdefault(target, {})[match[2]] = key
    hidden = set(_requisite_settings(project).get('hidden', []))
    rows = []
    for target, pair in groups.items():
        if target in hidden:
            for key in pair.values():
                project.header.pop(key, None)
                project.header_originals.pop(key, None)
            for candidate in project.candidates:
                if candidate.field in pair.values():
                    candidate.selected = False
            project.header.pop(target, None)
        elif any(key in project.header for key in pair.values()):
            project.header[target] = ' '.join(_format_coordinate(project.header.get(pair.get(direction), ''))
                                             for direction in ('from', 'to')
                                             if project.header.get(pair.get(direction), '').strip())
        else:
            project.header.pop(target, None)
        suffix = target.removeprefix('coordinate_range').replace('__', '.')
        suffix = ' ' + suffix.lstrip('.') if suffix else ''
        rows.append((target, 'Координаты от и до' + suffix))
    return rows


_range_previous_custom_rows = _card_custom_rows
def _card_custom_rows(project):
    rows = dict(_range_previous_custom_rows(project))
    rows.update((key, label) for key, label in _requisite_settings(project).get('custom', {}).items()
                if _requisite_family(label) == 'Координаты от и до')
    return list(rows.items())


def _range_source_keys(self, key):
    keys = _range_keys(key)
    if keys:
        if any(source in self.project.header for source in keys):
            return keys
        # Legacy coordinate keys can still back a pair from an older PDF parser.
        alternatives = [c.field for c in self.project.candidates] + list(self.project.header)
        mapped = {(_card_coordinate(source)[2]): source for source in alternatives
                  if _card_coordinate(source) and _range_for_source(source) == key}
        return tuple(mapped.get(direction, default) for direction, default in zip(('from', 'to'), keys))
    title = _requisite_settings(self.project).get('custom', {}).get(key, '')
    match = re.fullmatch(r'Координаты от и до(?: (\d+))?', title)
    if match:
        suffix = '__' + match[1] if match[1] and match[1] != '1' else ''
        return tuple('section_coordinate_' + direction + suffix for direction in ('from', 'to'))
    return None


_range_point_pattern = re.compile(r'\d{2}\s*[A-Za-zА-Яа-яЁё]\s*\+\s*\d+[.,]\d+\s*[-—–]\s*'
                                 r'\d{2}\s*[A-Za-zА-Яа-яЁё]\s*\+\s*\d+[.,]\d+')
_range_previous_header_changed = MainWindow._header_changed
def _range_header_changed(self, item):
    if self._loading or item.column() != 1:
        return _range_previous_header_changed(self, item)
    label = self.header_table.item(item.row(), 0)
    key = label.data(Qt.ItemDataRole.UserRole) if label else ''
    keys = _range_source_keys(self, key)
    if keys is None:
        return _range_previous_header_changed(self, item)
    text = item.text().strip()
    points = list(_range_point_pattern.finditer(text))
    if text and (len(points) != 2 or _range_point_pattern.sub('', text).strip()):
        with QSignalBlocker(self.header_table):
            item.setText(self.project.header.get(key, ''))
        self.statusBar().showMessage('Введите две координаты через пробел: сначала «от», затем «до».', 9000)
        return
    values = [_format_coordinate(point[0]) for point in points] if text else ['', '']
    for source, value in zip(keys, values):
        self.project.header[source] = value
    with QSignalBlocker(self.header_table):
        item.setText(' '.join(values).strip())
    _range_previous_header_changed(self, item)

MainWindow._header_changed = _range_header_changed


_range_previous_locate = MainWindow._locate_accepted_candidate
def _range_locate(self, item=None):
    index = item.row() if item is not None else self.candidates_table.currentRow()
    if not 0 <= index < len(self.project.candidates):
        return
    candidate = self.project.candidates[index]
    target = _range_for_source(candidate.field)
    if not target:
        return _range_previous_locate(self, item)
    if self.project.header.get(candidate.field) != candidate.value:
        return
    for row in range(self.header_table.rowCount()):
        label = self.header_table.item(row, 0)
        if label.data(Qt.ItemDataRole.UserRole) == target:
            with QSignalBlocker(self.header_table):
                value = self.header_table.item(row, 1)
                self.header_table.setCurrentItem(value, QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
                self.header_table.scrollToItem(value, QAbstractItemView.ScrollHint.PositionAtCenter)
            return
MainWindow._locate_accepted_candidate = _range_locate

_range_previous_accept = MainWindow.accept_candidate
def _range_accept(self):
    index = self.candidates_table.currentRow()
    if 0 <= index < len(self.project.candidates):
        candidate = self.project.candidates[index]
        target = _range_for_source(candidate.field) or (candidate.field if _range_keys(candidate.field) else None)
        if target:
            settings = _requisite_settings(self.project)
            if target in settings.get('hidden', []):
                settings['hidden'].remove(target)
                self.project.header[_REQUISITE_SETTINGS] = json.dumps(settings, ensure_ascii=False)
        if _range_keys(candidate.field):
            points = list(_range_point_pattern.finditer(candidate.value))
            if len(points) != 2 or _range_point_pattern.sub('', candidate.value).strip():
                self.statusBar().showMessage('Для пары координат нужны значения «от» и «до» через пробел.', 8000)
                return
            for key, point in zip(_range_source_keys(self, candidate.field), points):
                self.project.header[key] = _format_coordinate(point[0])
    _range_previous_accept(self)
    self._locate_accepted_candidate()
MainWindow.accept_candidate = _range_accept


_range_previous_populate_header = MainWindow._populate_header
def _range_populate_header(self):
    # Prevent the old automatic restoration of a selected manual candidate from
    # undoing the user's explicit deletion of a combined coordinate row.
    for target in _requisite_settings(self.project).get('hidden', []):
        keys = _range_keys(target)
        if keys:
            for candidate in self.project.candidates:
                if candidate.field == target or _range_for_source(candidate.field) == target:
                    candidate.selected = False
            for key in (*keys, target):
                self.project.header.pop(key, None)
                self.project.header_originals.pop(key, None)
    return _range_previous_populate_header(self)
MainWindow._populate_header = _range_populate_header
