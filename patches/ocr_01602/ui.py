"""Double-click the field label to inspect the accepted scanned value."""

_init_before_requisite_source_double_click = MainWindow.__init__


def _show_requisite_scanned_source(self, row, column):
    if self._loading or column != 0:
        return
    label, value = self.header_table.item(row, 0), self.header_table.item(row, 1)
    if label is None or value is None:
        return
    field = label.data(Qt.ItemDataRole.UserRole)
    endpoint = _canonical_endpoint(field)
    matches = [(index, candidate) for index, candidate in enumerate(self.project.candidates)
               if candidate.value == value.text() and candidate.evidence and
               (candidate.field == field or endpoint is not None and _canonical_endpoint(candidate.field) == endpoint)]
    # Do not show an unrelated OCR alternative as the source of a reference
    # or manually entered value. Prefer the explicitly accepted candidate.
    if not matches:
        self.statusBar().showMessage('У этого значения нет сохранённого отсканированного источника.', 6000)
        return
    index, candidate = max(matches, key=lambda match: (match[1].selected, any(e.bbox for e in match[1].evidence)))
    with QSignalBlocker(self.candidates_table):
        self.candidates_table.selectRow(index)
        self.candidates_table.scrollToItem(self.candidates_table.item(index, 0), QAbstractItemView.ScrollHint.PositionAtCenter)
    self._active_candidate_index = index
    self._display_evidence(candidate.evidence, f'{label.text()}: {value.text()}')


def _init_with_requisite_source_double_click(self, *args, **kwargs):
    _init_before_requisite_source_double_click(self, *args, **kwargs)
    self.header_table.cellDoubleClicked.connect(lambda row, column: _show_requisite_scanned_source(self, row, column))
    self.header_table.setToolTip('Щелчок по названию копирует значение. Двойной щелчок показывает источник отсканированного значения. Ctrl+C копирует выделенные строки.')


MainWindow.__init__ = _init_with_requisite_source_double_click
