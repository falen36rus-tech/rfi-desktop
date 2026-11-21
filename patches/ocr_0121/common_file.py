from datetime import datetime, timedelta
from copy import deepcopy

_COMMON_STATE = '_common_file_state'
_COMMON_SCALARS = {
    'AD': ('work_name', 'Наименование работ'),
    'AE': ('quality_plan', 'План качества'),
    'AF': ('inspection_date', 'Дата проверки'),
    'AH': ('inspection_time', 'Время проверки'),
    'BA': ('inspector', 'Инспектор по качеству'),
    'AY': ('inspector_position', 'Должность инспектора по качеству'),
    'BB': ('brigade', 'Бригада'),
    'AT': ('inspection_status', 'Статус проверки'),
    'AV': ('comments', 'Комментарии'),
}
_COMMON_EXTRAS = {
    'B': '№ пункта ПИИ', 'D': 'Тип работ', 'E': 'Рабочая документация',
    'F': '№ CIS/рев.0', 'G': '№ ОВР', 'I': 'Ответственный',
    'J': 'Дата отправки на формирование ОВР', 'K': 'RFI в работе (неделя)',
    'M': 'Комментарий исполнителя', 'AL': 'Титул', 'AM': 'Код сети',
    'AP': 'Диаметры из общего файла', 'AQ': 'Длины по бланку', 'AR': 'Стыки',
    'AS': 'Прилагаемые документы', 'AW': 'Комментарии реестра',
    'AX': 'Проверили — ФИО', 'AZ': 'Даты подписей', 'BC': 'Количество по реестру',
    'BD': 'ИГС из подписанной RFI', 'BE': 'ИГС из других источников',
    'BF': 'Связь с ИГС', 'BG': 'Виды ИГС', 'BH': 'Наличие ИГС',
    'BI': 'Несоответствие вида ИГС пункту', 'BJ': 'Длины ИГС — проект / факт (DWG)',
    'BK': 'Длины ИГС — проект / факт (PDF)', 'BL': 'ИГС не найдены',
}
_COMMON_QUANTITIES = {
    'N': 'Разработка грунта — RFI, м³', 'O': 'Разработка грунта — ОВР, м³',
    'P': 'Песчаное основание — RFI, м³', 'Q': 'Песчаное основание — ОВР, м³',
    'R': 'Труба — RFI, м', 'S': 'Труба — ИГС, м',
    'T': 'Изоляция стыков — RFI, шт', 'U': 'Изоляция стыков — ОВР, шт',
    'V': 'Обратная засыпка — RFI, м³', 'W': 'Обратная засыпка — ОВР, м³',
    'X': 'Гидроиспытание — RFI, м', 'Y': 'Гидроиспытание — ОВР, м',
    'Z': 'Колодцы — RFI, шт', 'AA': 'Колодцы — ИГС, шт',
    'AB': 'Герметизация вводов — RFI, шт', 'AC': 'Герметизация вводов — ОВР, шт',
}
for _column, (_key, _title) in _COMMON_SCALARS.items():
    HEADER_FIELDS.setdefault(_key, _title)
for _column, _title in {**_COMMON_EXTRAS, **_COMMON_QUANTITIES}.items():
    HEADER_FIELDS['common_' + _column] = _title
HEADER_FIELDS['common_coordinates'] = 'Координаты участка — список'
HEADER_FIELDS['common_sections'] = 'Обозначения участков — список'
HEADER_FIELDS['common_description'] = 'Описание работ по бланку'


def _common_path(self):
    configured = self._nv_config.get('common')
    if configured and Path(configured).is_file():
        return Path(configured)
    return _reference_file('NVK_RFI_Common.xlsx')


def _common_signature(path):
    stat = path.stat()
    return str(path.resolve()), stat.st_size, stat.st_mtime_ns


_common_init_previous = MainWindow.__init__
def _common_init(self, *args, **kwargs):
    self._common_index = None
    self._common_loading = False
    self._common_signature = None
    self._common_error = ''
    self._common_requests = {}
    _common_init_previous(self, *args, **kwargs)


MainWindow.__init__ = _common_init
def _common_skip_legacy_brigade_index(self):
    # The common row supplies brigade along with the other requisites.
    return
MainWindow._nv_start_index = _common_skip_legacy_brigade_index
_common_old_data_path = MainWindow._nv_data_path
def _common_data_path(self, key):
    return _common_path(self) if key == 'common' else _common_old_data_path(self, key)
MainWindow._nv_data_path = _common_data_path


def _common_files_menu(self):
    menu = QMenu(self)
    choices = [('common', 'Выбрать общий файл RFI…'), ('register', 'Выбрать реестр RFI…'),
               ('materials', 'Выбрать справочник материалов…'), ('works', 'Выбрать справочник видов работ…'),
               ('template', 'Выбрать шаблон буфера…')]
    for key, title in choices:
        menu.addAction(title).triggered.connect(lambda checked=False, key=key: self._nv_choose_file(key))
    menu.exec(self._nv_files_action.associatedObjects()[0].mapToGlobal(QPoint(10, 40)))
MainWindow._nv_files_menu = _common_files_menu


_common_old_choose_file = MainWindow._nv_choose_file
def _common_choose_file(self, key):
    if key != 'common':
        return _common_old_choose_file(self, key)
    path, _ = QFileDialog.getOpenFileName(self, 'Общий файл RFI', str(_common_path(self)), 'Excel (*.xlsx)')
    if not path:
        return
    try:
        header = next(iter(_nv_rows(path, 'НВК RFI', limit=1)), {})
        if header.get('A') != '№RFI' or '№RFI' not in header.get('AI', ''):
            raise ValueError('В общем файле нужен лист «НВК RFI» со столбцами A и AI для номера RFI.')
    except Exception as error:
        self._show_problem(str(error))
        return
    self._nv_config['common'] = path
    self._nv_config_path.parent.mkdir(parents=True, exist_ok=True)
    self._nv_config_path.write_text(json.dumps(self._nv_config, ensure_ascii=False), encoding='utf-8')
    self._common_signature = None
    self.statusBar().showMessage('Общий файл выбран. Примите номер RFI для заполнения реквизитов.', 10000)
MainWindow._nv_choose_file = _common_choose_file


def _common_start_index(self, path, signature):
    self._common_loading = True
    self._common_error = ''
    self._common_signature = signature
    def read():
        index = {'verified': {}, 'original': {}, 'records': {}}
        error = ''
        try:
            rows = iter(_nv_rows(path, 'НВК RFI'))
            header = next(rows, {})
            if header.get('A') != '№RFI' or '№RFI' not in header.get('AI', ''):
                raise ValueError('В общем файле не найдены столбцы A / AI номера RFI.')
            for number, row in enumerate(rows, 2):
                if not row.get('A') and not row.get('AI'):
                    continue
                index['records'][number] = row
                for field, column in (('verified', 'AI'), ('original', 'A')):
                    if key := _nv_rfi(row.get(column, '')):
                        index[field].setdefault(key, []).append(number)
        except Exception as exc:
            error = str(exc)
        self._common_index = index
        self._common_error = error
        self._common_loading = False
    threading.Thread(target=read, daemon=True).start()


def _common_state(project):
    try:
        return json.loads(project.header.get(_COMMON_STATE, '{}'))
    except (TypeError, ValueError):
        return {}


def _common_coordinates(row, project, values):
    from .supplied_fields import components, normalize_point
    from .extraction import _catalog_point
    description = row.get('L', '')
    description = re.sub(r'(?<=\d)в(?=\s+координат)', ' в', description, flags=re.I)
    description = re.sub(r'[AА]R[YyУу]П', 'AR/УП', description)
    explicit = {}
    for line in description.splitlines():
        text = _section_text(line)
        for match in _section_phrase.finditer(text):
            if re.search('[а-яё]', match['label'], re.I):
                pair = _section_nodes(match)
                axes = components(text[match.end():])
                explicit.setdefault(pair, axes)
    if explicit:
        for number, (pair, axes) in enumerate(explicit.items(), 1):
            suffix = f'__{number}' if number > 1 else ''
            values['section_from' + suffix], values['section_to' + suffix] = pair
            if len(axes) == 4:
                for start, direction in ((0, 'from'), (2, 'to')):
                    point = ' — '.join(axis.value for axis in axes[start:start+2])
                    if _catalog_point(point):
                        values['section_coordinate_' + direction + suffix] = point
        return
    raw = row.get('AN', '').strip()
    parts = components(raw)
    known_components = {(part.grid, part.axis, part.number) for part in parts}
    matched = set()
    for candidate in project.candidates:
        if not candidate.field.startswith('section_coordinate_'):
            continue
        axes = components(candidate.value)
        if len(axes) == 2 and all((part.grid, part.axis, part.number) in known_components for part in axes):
            matched.add(candidate.field)
            values.setdefault(candidate.field, normalize_point(candidate.value) or candidate.value)
    if raw and not matched:
        sections = {key.rsplit('__', 1)[-1] if '__' in key else '1'
                    for key in (c.field for c in project.candidates) if key.startswith('section_from')}
        if len(parts) == 4 and len(sections) <= 1:
            for offset, direction in ((0, 'from'), (2, 'to')):
                point = ' — '.join(part.value for part in parts[offset:offset+2])
                if _catalog_point(point):
                    values['section_coordinate_' + direction] = point
        else:
            values['common_coordinates'] = raw
    labels = row.get('AO', '').strip()
    identifiers = [piece.strip() for piece in labels.split(';') if piece.strip()]
    if len(identifiers) == 2 and not any(c.field.startswith('section_from__') for c in project.candidates):
        values['section_from'], values['section_to'] = map(_section_node, identifiers)
    elif labels:
        values['common_sections'] = labels


def _common_materials(row, project, values):
    from .extraction import _listed_material, _ITEM_SIZE, _ITEM_COUNT, _ITEM_LENGTH
    from .material_fields import split_field, field_key
    from decimal import Decimal
    from difflib import SequenceMatcher

    groups = {}
    for candidate in project.candidates:
        part = split_field(candidate.field)
        if part and part[0] == 'material':
            groups.setdefault(part[1], []).append(candidate.value)
    used = set()
    listed = set()
    normalize = lambda value: re.sub(r'[^а-яa-z0-9]', '', value.casefold())
    for line in row.get('L', '').splitlines():
        item = _listed_material(line)
        if not item or not item[2]:
            continue
        kind, name, _ = item
        if normalize(name) in listed:
            continue
        listed.add(normalize(name))
        if kind == 'футляр' and (marker := re.search(r'футляр\s*[:DД]', name[6:], re.I)):
            name = name[6 + marker.start():]
        dimension = _ITEM_SIZE.search(name)
        ranked = []
        for slot, options in groups.items():
            if slot in used:
                continue
            score = max(SequenceMatcher(None, normalize(name), normalize(option), autojunk=False).ratio() for option in options)
            if dimension:
                size = dimension[1].replace(',', '.')
                matches_size = any(re.search(r'(?<!\d)' + re.escape(size) + r'(?!\d)', value.replace(',', '.'))
                                   for candidate in project.candidates
                                   if (p := split_field(candidate.field)) and p[1] == slot
                                   for value in (candidate.value,))
                if matches_size:
                    score += .35
            ranked.append((score, slot))
        ranked.sort(reverse=True)
        if ranked and ranked[0][0] >= .65 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= .08):
            slot = ranked[0][1]
        elif ranked:
            # An uncertain link must not create a duplicate material group.
            continue
        else:
            slot = max([0, *groups, *used]) + 1
        used.add(slot)
        count, length = _ITEM_COUNT.search(name), _ITEM_LENGTH.search(name)
        clean = re.sub(r'[,; ]*(?:\d+(?:[.,]\d+)?\s*(?:шт\.?|pcs|[рp][сc][сcsѕ])\b).*$', '', name, flags=re.I)
        if length:
            clean = clean[:length.start()].rstrip(',; ')
        values[field_key('material', slot)] = clean.strip()
        if amount := count or length:
            values[field_key('quantity_rfi', slot)] = format(Decimal(amount[1].replace(',', '.')), 'f').replace('.', ',')
            values[field_key('material_unit', slot)] = 'шт' if count else 'м'


def _common_values(row, project):
    values = {key: row[column].strip() for column, (key, _) in _COMMON_SCALARS.items()
              if row.get(column, '').strip()}
    for column in {**_COMMON_EXTRAS, **_COMMON_QUANTITIES}:
        if value := row.get(column, '').strip():
            values['common_' + column] = value
    if not values.get('inspector') and row.get('AX'):
        values['inspector'] = row['AX'].strip()
    if not values.get('comments') and row.get('AW'):
        values['comments'] = row['AW'].strip()
        values.pop('common_AW', None)
    if not values.get('common_AL') and row.get('C'):
        values['common_AL'] = row['C'].strip()
    if value := values.get('inspection_date'):
        try:
            if re.fullmatch(r'\d{4,5}(?:\.0+)?', value):
                value = (datetime(1899, 12, 30) + timedelta(days=float(value))).strftime('%d.%m.%Y')
            datetime.strptime(value, '%d.%m.%Y')
            values['inspection_date'] = value
        except (ValueError, OverflowError):
            values.pop('inspection_date', None)
    status = values.get('inspection_status', '').casefold()
    states = {'accept': 'Принять', 'accept with comments': 'Принять с комментариями',
              'reject': 'Отклонить', 'cancel': 'Отменить', 'hold': 'Приостановить'}
    if status in states:
        values['inspection_status'] = states[status]
    elif status.startswith('принято'):
        values['inspection_status'] = 'Принять с комментариями' if 'коммент' in status else 'Принять'
    if row.get('L'):
        values['common_description'] = row['L'].strip()
    _common_coordinates(row, project, values)
    _common_materials(row, project, values)
    return values


def _common_lookup(self, document_id, number, attempt=0):
    if document_id not in self.project.document_states:
        return
    scoped = workspace.view(self.project, document_id)
    if scoped.header.get('rfi_number') != number:
        return
    previous = _common_state(scoped)
    if previous.get('number') and previous['number'] != number:
        for field in previous.get('values', {}):
            scoped.header.pop(field, None)
            scoped.header_originals.pop(field, None)
        scoped.header.pop(_COMMON_STATE, None)
        for candidate in scoped.candidates:
            if candidate.field in previous.get('values', {}):
                candidate.selected = False
        workspace.put(self.project, document_id, scoped)
        if self.project.active_document_id == document_id:
            self._refresh_document_fields()
    active = self.project.active_document_id == document_id
    request_key = document_id, number
    request = self._common_requests.setdefault(request_key, {'header': dict(scoped.header)})
    try:
        path = _common_path(self)
        signature = _common_signature(path)
    except OSError as error:
        if active:
            self.statusBar().showMessage('Общий файл недоступен: ' + str(error), 15000)
        self._common_requests.pop(request_key, None)
        return
    if not self._common_loading and (self._common_signature != signature or self._common_index is None):
        _common_start_index(self, path, signature)
    if self._common_loading:
        if active:
            self.statusBar().showMessage('Читается общий файл RFI. Реквизиты будут заполнены автоматически.')
        QTimer.singleShot(250, lambda: self._nv_lookup(document_id, number, attempt + 1))
        return
    if self._common_error:
        if active:
            self.statusBar().showMessage('Общий файл: ' + self._common_error, 15000)
        self._common_requests.pop(request_key, None)
        return
    index = self._common_index
    key = _nv_rfi(number)
    matches = index['verified'].get(key) or index['original'].get(key) or []
    if not matches:
        if active:
            self.statusBar().showMessage('RFI не найден в общем файле: ' + number, 15000)
        self._common_requests.pop(request_key, None)
        return
    old = _common_state(scoped)
    if old.get('number') == number and old.get('signature') == list(signature):
        self._common_requests.pop(request_key, None)
        return
    if len(matches) > 1:
        if not active:
            QTimer.singleShot(500, lambda: self._nv_lookup(document_id, number, attempt + 1))
            return
        options = [f'Строка {n} · {index["records"][n].get("AF", "")} · '
                   f'{index["records"][n].get("A", "")} · {index["records"][n].get("AD", "")[:80]}' for n in matches]
        chosen, accepted = QInputDialog.getItem(self, 'Несколько записей RFI', 'Выберите строку общего файла:', options, 0, False)
        if not accepted:
            self._common_requests.pop(request_key, None)
            return
        row_number = matches[options.index(chosen)]
    else:
        row_number = matches[0]
    row = index['records'][row_number]
    values = _common_values(row, scoped)
    imported = {}
    for field, value in values.items():
        # Edits made while the index was loading take precedence.
        if scoped.header.get(field) != request['header'].get(field):
            continue
        scoped.header[field] = value
        imported[field] = value
        for candidate in scoped.candidates:
            if candidate.field == field:
                candidate.selected = candidate.value == value
    scoped.header[_COMMON_STATE] = json.dumps({'number': number, 'row': row_number,
        'signature': signature, 'values': imported}, ensure_ascii=False)
    scoped.header_reviewed = False
    workspace.put(self.project, document_id, scoped)
    self._common_requests.pop(request_key, None)
    if active:
        self._refresh_document_fields()
        message = f'Общий файл: строка {row_number}, заполнено полей {len(imported)}.'
        if row.get('AF') and 'inspection_date' not in values:
            message += ' Дата в Excel некорректна — проверьте её вручную.'
        self.statusBar().showMessage(message, 20000)
    self._mark_dirty()
MainWindow._nv_lookup = _common_lookup


_common_old_all_rows = _all_requisite_rows
def _all_requisite_rows(project):
    return [(key, label) for key, label in _common_old_all_rows(project) if key != _COMMON_STATE]


_common_old_populate_candidates = MainWindow._populate_candidates
def _common_populate_candidates(self):
    _common_old_populate_candidates(self)
    imported = _common_state(self.project).get('values', {})
    for row, candidate in enumerate(self.project.candidates):
        if candidate.field in imported and self.project.header.get(candidate.field) != candidate.value:
            item = self.candidates_table.item(row, 2)
            item.setText('Для замены после сверки')
            item.setToolTip('Двойной щелчок ЛКМ заменит значение реквизита этим кандидатом из PDF.')
MainWindow._populate_candidates = _common_populate_candidates
