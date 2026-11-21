"""The explicitly requested 1C card fields, not the entire common workbook."""
_CARD_LABELS = {
    'rd_code': 'Шифр РД',
    'rfi_number': 'Номер RFI',
    'short_code': 'Короткий код',
    'inspection_status': 'Заключение осмотра',
    'inspector': 'Инспектор по качеству',
    'inspector_position': 'Должность',
    'inspection_date': 'Дата проверки',
    'brigade': 'Бригада',
    'quality_plan': 'План контроля качества',
    'work_name': 'Основание работ',
    'inspection_location': 'Место осмотра',
}
HEADER_FIELDS.update(_CARD_LABELS)


def _card_coordinate(key):
    return re.fullmatch(r'(section_coordinate_|work_coordinates_|coordinates_)(from|to)(?:__(\d+))?(?:__(\d+))?', key)


def _card_field(key):
    return key in _CARD_LABELS or bool(_card_coordinate(key)) or bool(re.fullmatch(r'rd_code__\d+', key))


def _card_rd_codes(text):
    text = re.sub('[‐‑‒–—−]', '-', str(text or '')).upper()
    # Read exactly six source blocks. Repeated DWG/PLN/SHM variants of the
    # same base RD become one code; distinct bases stay separate.
    return list(dict.fromkeys(re.sub(r'\s+', '', match[0]) for match in
                re.finditer(r'\bGCC(?:\s*-\s*[A-Z0-9]+){5}', text)))


def _card_short_code(number):
    match = re.search(r'-RFI-(\d+)(?=$|[_.\s])', str(number or ''), re.I)
    return match[1] if match else ''


_card_previous_common_values = _common_values
def _common_values(row, project):
    values = {key: value for key, value in _card_previous_common_values(row, project).items()
              if _card_field(key)}
    for slot, code in enumerate(_card_rd_codes(row.get('E', '')), 1):
        values['rd_code' + (f'__{slot}' if slot > 1 else '')] = code
    number = project.header.get('rfi_number') or row.get('AI') or row.get('A', '')
    if short := _card_short_code(number):
        values['short_code'] = short
    return values


def _card_custom_rows(project):
    allowed = {*_CARD_LABELS.values(), 'Координаты от', 'Координаты до'}
    return [(key, label) for key, label in _requisite_settings(project).get('custom', {}).items()
            if _requisite_family(label) in allowed]


def _card_clean(project):
    custom = dict(_card_custom_rows(project))
    removed = [key for key in project.header if
               not key.startswith('_') and not _card_field(key)]
    # Old manually added fields use _extra_ keys; retain only requested families.
    removed += [key for key in project.header if key.startswith('_extra_') and key not in custom]
    for key in removed:
        project.header.pop(key, None)
        project.header_originals.pop(key, None)
    for candidate in project.candidates:
        if candidate.field in removed:
            candidate.selected = False
    if removed:
        state = _common_state(project)
        if state:
            state['values'] = {key: value for key, value in state.get('values', {}).items() if _card_field(key)}
            project.header[_COMMON_STATE] = json.dumps(state, ensure_ascii=False)
    return bool(removed)


def _card_coordinate_layout(project):
    keys = set(project.header) | {c.field for c in project.candidates}
    primary = [key for key in keys if key.startswith('section_coordinate_') and _card_coordinate(key)]
    # Section pairs are authoritative. Legacy material points remain available
    # for source navigation, but must not add a second set of card coordinates.
    keys = primary or [key for key in keys if _card_coordinate(key)]
    if not keys:
        keys = ['section_coordinate_from', 'section_coordinate_to']
    def order(key):
        match = _card_coordinate(key)
        return int(match[3] or 1), int(match[4] or 1), match[2] == 'to', key
    result = []
    for key in sorted(keys, key=order):
        match = _card_coordinate(key)
        slot, segment = int(match[3] or 1), int(match[4] or 1)
        suffix = f' {slot}' if slot > 1 else ''
        if segment > 1:
            suffix = f' {slot}.{segment}'
        result.append((key, ('Координаты от' if match[2] == 'from' else 'Координаты до') + suffix))
    return result


def _all_requisite_rows(project):
    rows = [('rd_code', _CARD_LABELS['rd_code'])]
    rd_slots = sorted({int(match[1]) for key in project.header
                       if (match := re.fullmatch(r'rd_code__(\d+)', key))})
    rows += [(f'rd_code__{slot}', f'Шифр РД {slot}') for slot in rd_slots]
    rows += _card_coordinate_layout(project)
    rows += [(key, label) for key, label in _CARD_LABELS.items() if key != 'rd_code']
    return rows + [(key, label) for key, label in _card_custom_rows(project) if key not in dict(rows)]


def header_layout(project):
    hidden = set(_requisite_settings(project).get('hidden', []))
    return [(key, label) for key, label in _all_requisite_rows(project) if key not in hidden]


_card_previous_lookup = MainWindow._nv_lookup
def _card_lookup(self, document_id, number, attempt=0):
    if document_id in self.project.document_states:
        scoped = workspace.view(self.project, document_id)
        _card_clean(scoped)
        if scoped.header.get('rfi_number') == number:
            hidden = set(_requisite_settings(scoped).get('hidden', []))
            for key in _CARD_LABELS:
                if key not in hidden:
                    scoped.header.setdefault(key, '')
            if not any(key.startswith('section_coordinate_') for key in
                       [*scoped.header, *(c.field for c in scoped.candidates)]):
                for key in ('section_coordinate_from', 'section_coordinate_to'):
                    if key not in hidden:
                        scoped.header.setdefault(key, '')
            if not scoped.header.get('inspection_location') and 'inspection_location' not in hidden:
                locations = {c.value for c in scoped.candidates if c.field == 'inspection_location' and c.value.strip()}
                if len(locations) == 1:
                    scoped.header['inspection_location'] = locations.pop()
        # The short code follows the accepted RFI immediately, even while the
        # workbook index is loading. Leading zeroes are significant.
        if short := _card_short_code(number):
            scoped.header['short_code'] = short
        else:
            scoped.header.pop('short_code', None)
        state = _common_state(scoped)
        if state and state.get('card_schema') != 1:
            state['signature'] = []
            scoped.header[_COMMON_STATE] = json.dumps(state, ensure_ascii=False)
        workspace.put(self.project, document_id, scoped)
    result = _card_previous_lookup(self, document_id, number, attempt)
    if document_id in self.project.document_states:
        scoped = workspace.view(self.project, document_id)
        _card_clean(scoped)
        if short := _card_short_code(number):
            scoped.header['short_code'] = short
        state = _common_state(scoped)
        if state and state.get('number') == number and not self._common_loading:
            state['card_schema'] = 1
            scoped.header[_COMMON_STATE] = json.dumps(state, ensure_ascii=False)
        workspace.put(self.project, document_id, scoped)
        if self.project.active_document_id == document_id:
            self._refresh_document_fields()
    return result
MainWindow._nv_lookup = _card_lookup


_card_previous_accept = MainWindow.accept_candidate
def _card_accept(self):
    row = self.candidates_table.currentRow()
    if 0 <= row < len(self.project.candidates):
        candidate = self.project.candidates[row]
        if not _card_field(candidate.field):
            self.statusBar().showMessage('Этот кандидат не входит в выбранный состав реквизитов. Источник доступен для просмотра.', 9000)
            return
    return _card_previous_accept(self)
MainWindow.accept_candidate = _card_accept


_card_previous_init = MainWindow.__init__
def _card_init(self, *args, **kwargs):
    _card_previous_init(self, *args, **kwargs)
    for document_id in list(self.project.document_states):
        scoped = workspace.view(self.project, document_id)
        _card_clean(scoped)
        workspace.put(self.project, document_id, scoped)
    self._refresh_document_fields()
MainWindow.__init__ = _card_init


def _card_buffer_payload(self):
    # Keep the user's template order and 1C column captions, accepting its old
    # application names. Removed or absent requisites must not reappear in it.
    rows = list(_nv_rows(self._nv_data_path('template'), limit=2))
    if len(rows) < 2:
        raise ValueError('В шаблоне отсутствует строка «в программе».')
    layout = header_layout(self.project)
    labels = {_nv_section(label): key for key, label in HEADER_FIELDS.items()}
    labels.update({_nv_section(label): key for key, label in layout})
    aliases = {'RFI': 'rfi_number', 'Инспектор по качеству — ФИО': 'inspector',
               'Должность инспектора по качеству': 'inspector_position',
               'Статус проверки': 'inspection_status', 'План качества': 'quality_plan',
               'Наименование работ': 'work_name', 'Место проведения инспекции': 'inspection_location'}
    labels.update({_nv_section(label): key for label, key in aliases.items()})
    present = {key for key, _ in layout if key in self.project.header}
    fields, titles, unmapped = [], [], []
    def colnum(column):
        result = 0
        for char in column:
            result = result * 26 + ord(char) - 64
        return result
    for column in sorted(set(rows[0]) | set(rows[1]), key=colnum):
        if column == 'A':
            continue
        label = rows[1].get(column, '').strip()
        if not label and not rows[0].get(column, '').strip():
            continue
        key = labels.get(_nv_section(label))
        if key is None:
            unmapped.append(label or column)
        elif key in present and key not in fields:
            fields.append(key)
            titles.append(rows[0].get(column, '') or label)
    for key, label in layout:
        if key in present and key not in fields:
            fields.append(key)
            titles.append(label)
    return titles, [str(self.project.header.get(key, '') or '') for key in fields], unmapped
MainWindow._nv_payload = _card_buffer_payload
