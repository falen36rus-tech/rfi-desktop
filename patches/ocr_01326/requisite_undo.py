"""Use the same undoable deletion for the context menu and Delete."""

from collections import deque


def _delete_requisite_rows(self, rows):
    doc = self._doc()
    if not doc:
        return
    table = self.header_table
    keys = {table.item(row, 0).data(Qt.ItemDataRole.UserRole) for row in rows}
    if not keys:
        return
    settings = _requisite_settings(self.project)
    hidden = settings.setdefault('hidden', [])
    header = self.project.header
    originals = self.project.header_originals
    accepted = {key: header[key] for key in keys if key in header}
    original = {key: originals[key] for key in keys if key in originals}
    decisions = [(candidate, candidate.selected, candidate.needs_review)
                 for candidate in self.project.candidates if candidate.field in keys]
    self._requisite_deletions.setdefault(doc.id, deque(maxlen=30)).append((keys, accepted, original, decisions))
    for key in sorted(keys):
        if key not in hidden:
            hidden.append(key)
        header.pop(key, None)
        originals.pop(key, None)
    for candidate, _, _ in decisions:
        candidate.selected = False
        candidate.needs_review = False
    _save_requisite_rows(self, settings)
    self.statusBar().showMessage(f'Удалено реквизитов: {len(keys)}. Ctrl+Z — вернуть.', 5000)


def _remove_requisite_row(self, position):
    if not self._doc():
        return
    table = self.header_table
    row = table.rowAt(position.y())
    if row < 0:
        return
    selected = {index.row() for index in table.selectionModel().selectedRows()}
    rows = selected if row in selected else {row}
    menu = QMenu(self)
    action = menu.addAction('Удалить выделенные строки' if len(rows) > 1 else 'Удалить строку')
    if menu.exec(table.viewport().mapToGlobal(position)) == action:
        _delete_requisite_rows(self, rows)


def _undo_requisite_deletion(self):
    doc = self._doc()
    history = self._requisite_deletions.get(doc.id) if doc else None
    settings = _requisite_settings(self.project)
    hidden = settings.get('hidden', [])
    while history:
        keys, accepted, original, decisions = history.pop()
        keys.intersection_update(hidden)
        keys.difference_update(self.project.header)
        if not keys:
            continue
        settings['hidden'] = [key for key in hidden if key not in keys]
        self.project.header.update((key, value) for key, value in accepted.items() if key in keys)
        self.project.header_originals.update((key, value) for key, value in original.items() if key in keys)
        current_candidates = {id(candidate) for candidate in self.project.candidates}
        for candidate, selected, needs_review in decisions:
            if candidate.field in keys and id(candidate) in current_candidates:
                candidate.selected = selected
                candidate.needs_review = needs_review
        _save_requisite_rows(self, settings)
        self.statusBar().showMessage(f'Восстановлено реквизитов: {len(keys)}.', 5000)
        return


_init_before_requisite_undo = MainWindow.__init__


def _init_requisite_undo(self, *args, **kwargs):
    self._requisite_deletions = {}
    _init_before_requisite_undo(self, *args, **kwargs)
    table = self.header_table
    self._requisite_delete_shortcut = QShortcut(QKeySequence('Delete'), table)
    self._requisite_delete_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
    self._requisite_delete_shortcut.activated.connect(
        lambda: _delete_requisite_rows(self, {index.row() for index in table.selectionModel().selectedRows()}))
    self._requisite_undo_shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Undo), table)
    self._requisite_undo_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
    self._requisite_undo_shortcut.activated.connect(lambda: _undo_requisite_deletion(self))


MainWindow.__init__ = _init_requisite_undo
