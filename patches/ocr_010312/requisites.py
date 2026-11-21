from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QWidget

_REQUISITE_SETTINGS = '_requisite_rows'
_requisite_base_layout = header_layout


def _requisite_settings(project):
    try:
        return json.loads(project.header.get(_REQUISITE_SETTINGS, '{}'))
    except (TypeError, ValueError):
        return {}


def _all_requisite_rows(project):
    custom = _requisite_settings(project).get('custom', {})
    rows = [(key, label) for key, label in _requisite_base_layout(project)
            if key != _REQUISITE_SETTINGS and key not in custom]
    return rows + list(custom.items())


def header_layout(project):
    hidden = set(_requisite_settings(project).get('hidden', []))
    return [(key, label) for key, label in _all_requisite_rows(project) if key not in hidden]


def _save_requisite_rows(self, settings):
    self.project.header[_REQUISITE_SETTINGS] = json.dumps(settings, ensure_ascii=False)
    self.project.header_reviewed = False
    self.refresh_all()
    self._mark_dirty()


def _remove_requisite_row(self, position):
    if not self._doc():
        return
    row = self.header_table.rowAt(position.y())
    label = self.header_table.item(row, 0) if row >= 0 else None
    if label is None:
        return
    selected = {index.row() for index in self.header_table.selectionModel().selectedRows()}
    rows = sorted(selected) if row in selected else [row]
    keys = {self.header_table.item(index, 0).data(Qt.ItemDataRole.UserRole) for index in rows}
    menu = QMenu(self)
    remove = menu.addAction('Удалить выделенные строки' if len(keys) > 1 else 'Удалить строку')
    if menu.exec(self.header_table.viewport().mapToGlobal(position)) != remove:
        return
    settings = _requisite_settings(self.project)
    hidden = settings.setdefault('hidden', [])
    for key in sorted(keys):
        if key not in hidden:
            hidden.append(key)
        self.project.header.pop(key, None)
        self.project.header_originals.pop(key, None)
    for candidate in self.project.candidates:
        if candidate.field in keys:
            candidate.selected = False
            candidate.needs_review = False
    _save_requisite_rows(self, settings)


def _requisite_family(label):
    return re.sub(r' \d+(?:\.\d+)?$', '', label)


def _add_requisite_row(self, family):
    settings = _requisite_settings(self.project)
    hidden = settings.setdefault('hidden', [])
    all_rows = _all_requisite_rows(self.project)
    family_rows = [(key, label) for key, label in all_rows if _requisite_family(label) == family]
    visible = [(key, label) for key, label in family_rows if key not in hidden]
    if visible:
        numbers = [int(label[len(family):].strip().split('.')[0] or 1) for _, label in visible]
        title = f'{family} {max(numbers) + 1}'
    else:
        title = family_rows[0][1]
    restored = next((key for key, label in family_rows if label == title and key in hidden), None)
    if restored:
        hidden.remove(restored)
        self.project.header.pop(restored, None)
    else:
        from uuid import uuid4
        settings.setdefault('custom', {})['_extra_' + uuid4().hex] = title
    _save_requisite_rows(self, settings)


def _add_requisite_menu(self):
    if not self._doc():
        return
    menu = QMenu(self)
    for name in dict.fromkeys(_requisite_family(label) for _, label in _all_requisite_rows(self.project)):
        action = menu.addAction(name)
        action.triggered.connect(lambda checked=False, family=name: _add_requisite_row(self, family))
    menu.exec(self._add_requisite_button.mapToGlobal(QPoint(0, self._add_requisite_button.height())))


_requisite_previous_init = MainWindow.__init__
def _requisite_init(self, *args, **kwargs):
    _requisite_previous_init(self, *args, **kwargs)
    for toolbar in self.findChildren(QToolBar):
        for action in toolbar.actions():
            if action.text() in {'Память исправлений', 'Анализ схем'}:
                toolbar.removeAction(action)
    panel = QWidget(self.tabs.tabBar())
    layout = QHBoxLayout(panel)
    layout.setContentsMargins(0, 0, 0, 0)
    self._add_requisite_button = QPushButton('Добавить реквизит ▾', panel)
    self._add_requisite_button.clicked.connect(lambda: _add_requisite_menu(self))
    layout.addWidget(self._add_requisite_button)
    layout.addWidget(self._nv_copy_button)
    self.tabs.tabBar().setTabButton(0, QTabBar.ButtonPosition.RightSide, panel)
    self._nv_copy_button.show()
    self.header_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    self.header_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    self.header_table.customContextMenuRequested.connect(lambda position: _remove_requisite_row(self, position))


MainWindow.__init__ = _requisite_init
