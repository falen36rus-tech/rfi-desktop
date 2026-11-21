from .extraction import _SECTION_REFERENCE_FILE, _index_section_reference, _section_reference_path

_choose_before_section_reference = MainWindow._nv_choose_file


def _choose_section_reference(self, key):
    if key != 'sections':
        return _choose_before_section_reference(self, key)
    filename, _ = QFileDialog.getOpenFileName(self, 'Справочник участков и координат', str(_section_reference_path()), 'Excel (*.xlsx)')
    if not filename:
        return
    path = Path(filename)
    try:
        stat = path.stat()
        if not _index_section_reference(path, stat.st_size, stat.st_mtime_ns):
            raise ValueError('В таблице нет участков с читаемыми координатами.')
        settings = {**self._nv_config, 'sections': filename}
        self._nv_config_path.parent.mkdir(parents=True, exist_ok=True)
        self._nv_config_path.write_text(json.dumps(settings, ensure_ascii=False), encoding='utf-8')
    except Exception as error:
        self._show_problem(f'Не удалось подключить справочник участков. {error}')
        return
    self._nv_config = settings
    self.statusBar().showMessage('Справочник участков подключён. Он будет применён при следующей обработке PDF.', 10000)


def _files_menu_with_sections(self):
    menu = QMenu(self)
    choices = (
        ('common', 'Выбрать общий файл RFI…'),
        ('register', 'Выбрать реестр RFI…'),
        ('materials', 'Выбрать справочник материалов…'),
        ('works', 'Выбрать справочник видов работ…'),
        ('sections', f'Справочник «{Path(_SECTION_REFERENCE_FILE).stem}»…'),
        ('template', 'Выбрать шаблон буфера…'),
    )
    for key, label in choices:
        action = menu.addAction(label)
        action.triggered.connect(lambda checked=False, option=key: self._nv_choose_file(option))
        if key == 'sections':
            action.setToolTip(str(_section_reference_path()))
    menu.setToolTipsVisible(True)
    menu.exec(self._nv_files_action.associatedObjects()[0].mapToGlobal(QPoint(10, 40)))


MainWindow._nv_choose_file = _choose_section_reference
MainWindow._nv_files_menu = _files_menu_with_sections
