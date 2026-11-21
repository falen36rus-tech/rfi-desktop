_choose_before_1c_sections = MainWindow._nv_choose_file


def _choose_with_1c_sections(self, key):
    if key != _NV_1C_SECTIONS_KEY:
        return _choose_before_1c_sections(self, key)
    filename, _ = QFileDialog.getOpenFileName(self, 'Справочник участков трубопроводов из 1С',
                                              str(_nv_1c_sections_path(self)), 'Excel (*.xlsx)')
    if not filename:
        return
    try:
        if not _load_1c_sections(Path(filename)):
            raise ValueError('В таблице нет участков с шифром РД и сетью.')
        settings = {**self._nv_config, key: filename}
        self._nv_config_path.parent.mkdir(parents=True, exist_ok=True)
        self._nv_config_path.write_text(json.dumps(settings, ensure_ascii=False), encoding='utf-8')
    except (OSError, ValueError, KeyError, _nv_zip.BadZipFile, _nv_xml.ParseError) as error:
        self._show_problem(f'Не удалось подключить выгрузку 1С. {error}')
        return
    self._nv_config = settings
    self.statusBar().showMessage('Выгрузка 1С подключена для копирования реквизитов.', 10000)


MainWindow._nv_choose_file = _choose_with_1c_sections

def _files_menu_with_sections(self):
    menu = QMenu(self)
    choices = (
        ('common', 'Выбрать общий файл RFI…'),
        ('register', 'Выбрать реестр RFI…'),
        ('materials', 'Выбрать справочник материалов…'),
        ('works', 'Выбрать справочник видов работ…'),
        ('sections', f'Справочник «{Path(_SECTION_REFERENCE_FILE).stem}»…'),
        (_NV_1C_SECTIONS_KEY, 'Справочник участков трубопроводов из 1С…'),
        ('template', 'Выбрать шаблон буфера…'),
    )
    for key, label in choices:
        action = menu.addAction(label)
        action.triggered.connect(lambda checked=False, option=key: self._nv_choose_file(option))
        if key == 'sections':
            action.setToolTip(str(_section_reference_path()))
        if key == _NV_1C_SECTIONS_KEY:
            action.setToolTip(str(_nv_1c_sections_path(self)))
    menu.setToolTipsVisible(True)
    menu.exec(self._nv_files_action.associatedObjects()[0].mapToGlobal(QPoint(10, 40)))



MainWindow._nv_files_menu = _files_menu_with_sections

