"""Copy accepted values and navigate from a requisite to its candidate."""

from PySide6.QtGui import QShortcut


def _copy_selected_requisite_values(self):
    table = self.header_table
    rows = sorted(index.row() for index in table.selectionModel().selectedRows())
    if rows:
        values = [table.item(row, 1).text() for row in rows]
        QApplication.clipboard().setText('\n'.join(values))


def _requisite_clicked(self, row, column):
    table = self.header_table
    modifiers = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    if self._loading or QApplication.keyboardModifiers() & modifiers or len(table.selectedItems()) > table.columnCount():
        return

    label = table.item(row, 0)
    value = table.item(row, 1).text()
    if column == 0 and value:
        QApplication.clipboard().setText(value)

    field = label.data(Qt.ItemDataRole.UserRole)
    endpoint = _canonical_endpoint(field)
    options = [(index, candidate) for index, candidate in enumerate(self.project.candidates)
               if candidate.field == field or (endpoint is not None and _canonical_endpoint(candidate.field) == endpoint)]
    candidates = self.candidates_table
    if not options:
        with QSignalBlocker(candidates):
            candidates.selectionModel().clear()
        self._active_candidate_index = None
        self._display_evidence([], f'{label.text()}: {value}')
        self.statusBar().showMessage(f'Для реквизита «{label.text()}» нет кандидата в списке.', 6000)
        return

    def rank(option):
        _, candidate = option
        return bool(candidate.evidence), candidate.value == value, candidate.selected

    index, _ = max(options, key=rank)
    with QSignalBlocker(candidates):
        candidates.selectRow(index)
        candidates.scrollToItem(candidates.item(index, 0), QAbstractItemView.ScrollHint.PositionAtCenter)
    self._candidate_selected()


_requisite_interactions_previous_init = MainWindow.__init__


def _init_requisite_interactions(self, *args, **kwargs):
    _requisite_interactions_previous_init(self, *args, **kwargs)
    self.header_table.cellClicked.connect(lambda row, column: _requisite_clicked(self, row, column))
    self.header_table.setToolTip('Щелчок по названию копирует принятое значение. Для нескольких строк выделите их и нажмите Ctrl+C.')
    self._requisite_copy_shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Copy), self.header_table)
    self._requisite_copy_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
    self._requisite_copy_shortcut.activated.connect(lambda: _copy_selected_requisite_values(self))


MainWindow.__init__ = _init_requisite_interactions
