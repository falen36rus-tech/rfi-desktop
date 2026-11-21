"""Undo added and deleted requisite rows in the current document."""

from copy import deepcopy
from collections import deque

_add_before_row_history = _add_requisite_row
_delete_before_row_history = _delete_requisite_rows
_init_before_row_history = MainWindow.__init__


def _row_snapshot(self):
    return (deepcopy(self.project.header), deepcopy(self.project.header_originals),
            [(candidate, candidate.selected, candidate.needs_review) for candidate in self.project.candidates],
            self.project.header_reviewed)


def _record_row_action(self, before, document_id):
    if document_id != self.project.active_document_id:
        return
    after = self.project.header
    keys = {key for key in before[0].keys() | after.keys() if before[0].get(key) != after.get(key)
            or (key in before[0]) != (key in after)}
    if keys:
        self._row_history.setdefault(document_id, deque(maxlen=50)).append(
            (self._doc(), keys, before))


def _add_requisite_row(self, family):
    if not self._doc():
        return
    document_id = self.project.active_document_id
    before = _row_snapshot(self)
    _add_before_row_history(self, family)
    _record_row_action(self, before, document_id)


def _delete_requisite_rows(self, rows):
    if not self._doc() or not rows:
        return
    document_id = self.project.active_document_id
    before = _row_snapshot(self)
    _delete_before_row_history(self, rows)
    _record_row_action(self, before, document_id)


def _undo_requisite_deletion(self):
    document_id = self.project.active_document_id
    history = self._row_history.get(document_id)
    if not history:
        return
    state, keys, before = history.pop()
    if self._doc() is not state:
        history.clear()
        return
    header, originals, decisions, reviewed = before
    for key in keys:
        if key in header:
            self.project.header[key] = header[key]
        else:
            self.project.header.pop(key, None)
        if key in originals:
            self.project.header_originals[key] = originals[key]
        else:
            self.project.header_originals.pop(key, None)
    current = {id(candidate) for candidate in self.project.candidates}
    for candidate, selected, needs_review in decisions:
        if id(candidate) in current and candidate.field in keys:
            candidate.selected, candidate.needs_review = selected, needs_review
    self.project.header_reviewed = reviewed
    self.refresh_all()
    self._mark_dirty()
    self.statusBar().showMessage('Изменение реквизитов отменено.', 5000)
    self.header_table.setFocus()


def _init_with_row_history(self, *args, **kwargs):
    self._row_history = {}
    _init_before_row_history(self, *args, **kwargs)
    self._requisite_undo_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)


MainWindow.__init__ = _init_with_row_history
