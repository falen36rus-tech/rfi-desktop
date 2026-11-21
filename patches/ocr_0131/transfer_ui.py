# Appended to the tested 0.12.1 UI; OCR, candidates and legacy buffer stay intact.
from . import transfer as _exchange
from PySide6.QtWidgets import QDialog, QTabWidget, QTableWidget, QTableWidgetItem, QComboBox, QVBoxLayout, QHBoxLayout, QPlainTextEdit, QHeaderView, QAbstractItemView, QLabel, QPushButton, QWidget, QFileDialog, QTreeWidget, QTreeWidgetItem

_exchange_previous_rows = _all_requisite_rows
def _all_requisite_rows(project):
    return [(key, title) for key, title in _exchange_previous_rows(project) if key != _exchange.STATE_KEY]


def _exchange_catalog(self):
    path = _reference_file('1C_Catalog.json')
    if not path.is_file():
        return {}
    return _exchange.load_catalog(path)


class _TransferDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.document_id = owner.project.active_document_id
        self.header = dict(owner.project.header)
        self.state = _exchange.read_state(self.header)
        try:
            self.catalog = _exchange_catalog(owner)
            self.catalog_error = ''
        except Exception as error:
            self.catalog = {}
            self.catalog_error = 'Не удалось прочитать справочник 1С: ' + str(error)
        self.state = _exchange.auto_bind(self.header, self.state, self.catalog)
        self.setWindowTitle('Подготовка RFI для 1С')
        self.resize(1250, 800)
        self._busy = False
        layout = QVBoxLayout(self)
        self.summary = QLabel('')
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        top = QHBoxLayout()
        top.addWidget(QLabel('Вид контроля:'))
        self.control = QComboBox()
        for title, value in [('Выберите вид контроля', ''), ('Приёмочный контроль', 'acceptance'),
                             ('Операционный контроль', 'operational'), ('Входной контроль', 'incoming')]:
            self.control.addItem(title, value)
        self.control.setCurrentIndex(max(0, self.control.findData(self.state.get('control_type', ''))))
        self.control.currentIndexChanged.connect(self.update_preview)
        top.addWidget(self.control)
        top.addStretch()
        choose = QPushButton('Загрузить объекты 1С…')
        choose.clicked.connect(self.import_catalog)
        top.addWidget(choose)
        layout.addLayout(top)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.header_table = self.table(['Реквизит', 'Принятое значение', 'Соответствие в 1С'])
        self.section_table = self.table(['№', 'Участок от', 'Участок до', 'Координаты от', 'Координаты до', 'Трубопровод / участок в 1С'])
        self.material_table = self.table(['№', 'Принятый материал', 'Участок', 'Строка материала в 1С', 'Группа работ', 'По РД', 'По RFI', 'Ед.'])
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.structure = QTreeWidget()
        self.structure.setHeaderLabels(['Участок / группа работ / материал', 'По РД', 'По RFI', 'Ед.'])
        self.tabs.addTab(self.header_table, 'Реквизиты')
        self.tabs.addTab(self.section_table, 'Участки')
        self.tabs.addTab(self.material_table, 'Материалы и группы работ')
        self.tabs.addTab(self.structure, 'Итоговая структура')
        self.tabs.addTab(self.preview, 'Проверка и пакет')
        note = QLabel('Выгрузка объектов 1С — отдельный JSON с идентификаторами. Обычные справочники Excel продолжают работать. '
                      'Копирование пакета не означает отправку в 1С; подключение API ещё не настроено.')
        note.setWordWrap(True)
        layout.addWidget(note)
        bottom = QHBoxLayout()
        for title, callback in [('Сохранить соответствия', self.persist),
                                ('Сохранить пакет JSON…', self.save_package),
                                ('Копировать пакет JSON', self.copy_package), ('Закрыть', self.reject)]:
            button = QPushButton(title)
            button.clicked.connect(callback)
            bottom.addWidget(button)
        layout.addLayout(bottom)
        self.populate()

    def table(self, labels):
        table = QTableWidget(0, len(labels))
        table.setHorizontalHeaderLabels(labels)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().hide()
        return table

    def item(self, table, row, column, value):
        item = QTableWidgetItem(str(value or ''))
        item.setToolTip(str(value or ''))
        table.setItem(row, column, item)

    def combo(self, table, row, column, choices, selected, callback):
        combo = QComboBox()
        combo.setMinimumWidth(190)
        combo.setMaxVisibleItems(20)
        for title, value in choices:
            combo.addItem(title, value)
        combo.setCurrentIndex(max(0, combo.findData(selected)))
        combo.currentIndexChanged.connect(lambda index: callback(combo.currentData()))
        table.setCellWidget(row, column, combo)
        return combo

    def populate(self):
        self._busy = True
        for table in (self.header_table, self.section_table, self.material_table):
            # Replaced cell widgets use deleteLater; hide immediately to avoid overlays.
            for row in range(table.rowCount()):
                for column in range(table.columnCount()):
                    widget = table.cellWidget(row, column)
                    if widget:
                        widget.hide()
            table.clearContents()
            table.setRowCount(0)
        sections, materials = _exchange.accepted_rows(self.header)
        labels = dict(header_layout(self.owner.project))
        rows = [(key, value) for key, value in self.header.items() if not key.startswith('_') and str(value or '').strip()]
        self.header_table.setRowCount(len(rows))
        for index, (key, value) in enumerate(rows):
            self.item(self.header_table, index, 0, labels.get(key, key))
            self.item(self.header_table, index, 1, value)
            if key in _exchange.REF_FIELDS:
                refs = self.catalog.get('references', {}).get(key, [])
                choices = [('Не сопоставлено', '')] + [(r['name'] + ' · ' + r['id'], r['id']) for r in refs]
                self.combo(self.header_table, index, 2, choices,
                           self.state['references'].get(key, {}).get('id', ''),
                           lambda target, key=key: self.set_reference(key, target))
            else:
                self.item(self.header_table, index, 2, 'Значение реквизита')
        self.section_table.setRowCount(len(sections))
        choices = [('Не сопоставлено', '')] + [(f'{s["from"]} → {s["to"]} · {s.get("rd", "")} · {s["id"]}', s['id'])
                                                for s in self.catalog.get('sections', [])]
        for index, (slot, row) in enumerate(sections.items()):
            for col, value in enumerate([slot, row.get('section_from'), row.get('section_to'),
                                         row.get('section_coordinate_from'), row.get('section_coordinate_to')]):
                self.item(self.section_table, index, col, value)
            self.combo(self.section_table, index, 5, choices, self.state['sections'].get(str(slot), {}).get('target_id', ''),
                       lambda value, slot=slot: self.set_section(slot, value))
        self.material_table.setRowCount(len(materials))
        group_index = {g['id']: g for g in self.catalog.get('groups', [])}
        section_choices = [('Выберите участок', None)] + [(f'{slot}: {row.get("section_from", "?")} → {row.get("section_to", "?")}', slot)
                                                         for slot, row in sections.items()]
        for index, (slot, row) in enumerate(materials.items()):
            binding = self.state['materials'].get(str(slot), {})
            section_id = self.state['sections'].get(str(binding.get('section_slot')), {}).get('target_id')
            matches = [m for m in self.catalog.get('materials', []) if group_index[m['group_id']]['section_id'] == section_id]
            choices = [('Не сопоставлено', '')] + [(m['name'] + ' · ' + group_index[m['group_id']]['code'] + ' · ' + m['id'], m['id']) for m in matches]
            target = next((m for m in matches if m['id'] == binding.get('target_id')), {})
            self.item(self.material_table, index, 0, slot)
            self.item(self.material_table, index, 1, row['material'])
            self.combo(self.material_table, index, 2, section_choices, binding.get('section_slot'),
                       lambda value, slot=slot: self.set_material_section(slot, value))
            self.combo(self.material_table, index, 3, choices, binding.get('target_id', ''),
                       lambda value, slot=slot: self.set_material(slot, value))
            self.item(self.material_table, index, 4, group_index.get(target.get('group_id'), {}).get('code', ''))
            self.item(self.material_table, index, 5, row.get('quantity_design', target.get('quantity_design', '')))
            self.item(self.material_table, index, 6, row.get('quantity_rfi', ''))
            self.item(self.material_table, index, 7, row.get('material_unit', ''))
        for table in (self.header_table, self.section_table, self.material_table):
            table.resizeColumnsToContents()
            for col in range(table.columnCount()):
                table.setColumnWidth(col, min(400, max(65, table.columnWidth(col))))
        self._busy = False
        self.update_preview()

    def set_reference(self, key, target):
        self.state['references'][key] = {'value': self.header.get(key, ''), 'id': target}
        self.update_preview()

    def set_section(self, slot, value):
        self.state['sections'][str(slot)].update(target_id=value, manual=True)
        for binding in self.state['materials'].values():
            if binding.get('section_slot') == slot:
                binding.pop('target_id', None)
                binding.pop('manual', None)
        self.state = _exchange.auto_bind(self.header, self.state, self.catalog)
        self.populate()

    def set_material_section(self, slot, value):
        binding = self.state['materials'][str(slot)]
        binding.update(section_slot=value, target_id='', manual=True)
        self.populate()

    def set_material(self, slot, value):
        self.state['materials'][str(slot)].update(target_id=value, manual=True)
        self.populate()

    def update_preview(self, *args):
        if self._busy:
            return
        self.state['control_type'] = self.control.currentData()
        self.package, self.state = _exchange.build_package(self.header, self.state, self.catalog, self.document_id)
        validation = self.package['validation']
        self.summary.setText(f'RFI: {self.header.get("rfi_number", "не принят")} · '
                             f'Участков: {len(self.package["sections"])} · '
                             f'Ошибок подготовки: {len(validation["errors"])} · Предупреждений: {len(validation["warnings"])}'
                             + ('\n' + self.catalog_error if self.catalog_error else ''))
        messages = ['ПРОВЕРКА ПОДГОТОВКИ (не подтверждение загрузки в 1С)']
        messages += ['Ошибка: ' + value for value in validation['errors']]
        messages += ['Предупреждение: ' + value for value in validation['warnings']]
        self.preview.setPlainText('\n'.join(messages) + '\n\n' + json.dumps(self.package, ensure_ascii=False, indent=2))
        self.structure.clear()
        for section in self.package['sections']:
            node = QTreeWidgetItem(self.structure, [section['from'] + ' → ' + section['to']])
            node.setToolTip(0, section['coordinates_from'] + '\n' + section['coordinates_to'])
            for group in section['groups']:
                parent = QTreeWidgetItem(node, [group['code'] + ' · ' + group['name']])
                for material in group['materials']:
                    QTreeWidgetItem(parent, [material['name'], material['quantity_design'] or '',
                                             material['quantity_rfi'] or '', material['unit']])
        if self.package['unassigned_materials']:
            parent = QTreeWidgetItem(self.structure, ['Материалы без подтверждённой связи с группой работ'])
            for material in self.package['unassigned_materials']:
                QTreeWidgetItem(parent, [material['name'], material['quantity_design'] or '',
                                         material['quantity_rfi'] or '', material['unit']])
        self.structure.expandAll()
        self.structure.resizeColumnToContents(0)

    def persist(self):
        if self.owner.project.active_document_id != self.document_id:
            self.owner._show_problem('Выбран другой документ. Откройте подготовку заново.')
            return False
        self.update_preview()
        self.owner.project.header[_exchange.STATE_KEY] = json.dumps(self.state, ensure_ascii=False)
        self.owner._mark_dirty()
        workspace.store_active(self.owner.project)
        self.owner.statusBar().showMessage('Соответствия сохранены для выбранного PDF. Передача в 1С не выполнялась.', 10000)
        return True

    def import_catalog(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Выгрузка объектов и строк 1С', '', 'JSON (*.json)')
        if not path:
            return
        try:
            catalog = _exchange.load_catalog(path)
            destination = _reference_file('1C_Catalog.json')
            raw = Path(path).read_bytes()
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_suffix('.tmp')
            temporary.write_bytes(raw)
            temporary.replace(destination)
            self.catalog = catalog
            self.catalog_error = ''
            self.state = _exchange.auto_bind(self.header, self.state, catalog)
            self.populate()
        except Exception as error:
            self.owner._show_problem('Справочник не подключён: ' + str(error))

    def save_package(self):
        if not self.persist():
            return
        filename = re.sub(r'[^\w.-]', '_', self.header.get('rfi_number', 'RFI')) + '.json'
        path, _ = QFileDialog.getSaveFileName(self, 'Сохранить подготовленный пакет (не отправка в 1С)', filename, 'JSON (*.json)')
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(self.package, ensure_ascii=False, indent=2), encoding='utf-8')
            self.owner.statusBar().showMessage('Пакет сохранён. Замечания проверки включены в JSON; данные в 1С не отправлены.', 10000)
        except OSError as error:
            self.owner._show_problem('Не удалось сохранить пакет: ' + str(error))

    def copy_package(self):
        if self.persist():
            QApplication.clipboard().setText(json.dumps(self.package, ensure_ascii=False, indent=2))
            self.owner.statusBar().showMessage('Скопирован пакет JSON для принимающей обработки. Обычная вставка в поля 1С его не загружает.', 12000)


def _open_transfer(self):
    if not self.project.active_document_id or not self._doc():
        self.statusBar().showMessage('Сначала выберите PDF и примите нужные реквизиты.', 8000)
        return
    if getattr(self, '_common_loading', False):
        self.statusBar().showMessage('Дождитесь заполнения реквизитов из общего файла.', 8000)
        return
    _TransferDialog(self).exec()


_exchange_previous_init = MainWindow.__init__
def _exchange_init(self, *args, **kwargs):
    _exchange_previous_init(self, *args, **kwargs)
    self.prepare_1c_action = QAction('Подготовить для 1С', self)
    self.prepare_1c_action.triggered.connect(lambda checked=False: self.open_transfer())
    toolbars = self.findChildren(QToolBar)
    if toolbars:
        toolbars[0].addAction(self.prepare_1c_action)
MainWindow.__init__ = _exchange_init
MainWindow.open_transfer = _open_transfer
