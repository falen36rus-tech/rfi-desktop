"""Single clicks locate an already accepted value without accepting or editing."""
def _locate_accepted_candidate(self, item=None):
    if self._loading:
        return
    index = item.row() if item is not None else self.candidates_table.currentRow()
    if not 0 <= index < len(self.project.candidates):
        return
    candidate = self.project.candidates[index]
    # Equality also covers values populated from the common Excel. A different
    # alternative for the same field must never masquerade as an accepted value.
    if not candidate.value or self.project.header.get(candidate.field) != candidate.value:
        return
    table = self.header_table
    for row in range(table.rowCount()):
        label = table.item(row, 0)
        if label is None or label.data(Qt.ItemDataRole.UserRole) != candidate.field:
            continue
        value = table.item(row, 1)
        if value is None:
            return
        # Preserve the candidate's PDF highlight and active source: the header's
        # selection handler must not replace them while locating the row.
        with QSignalBlocker(table):
            table.setCurrentItem(value, QItemSelectionModel.SelectionFlag.ClearAndSelect
                                 | QItemSelectionModel.SelectionFlag.Rows)
            table.scrollToItem(value, QAbstractItemView.ScrollHint.PositionAtCenter)
        return


_candidate_navigation_previous_init = MainWindow.__init__
def _candidate_navigation_init(self, *args, **kwargs):
    _candidate_navigation_previous_init(self, *args, **kwargs)
    # itemClicked also fires when clicking an already selected candidate again.
    self.candidates_table.itemClicked.connect(self._locate_accepted_candidate)
    self.candidates_table.setToolTip('Один щелчок показывает источник и строку уже принятого значения. '
                                    'Двойной щелчок ЛКМ принимает или заменяет значение.')
MainWindow._locate_accepted_candidate = _locate_accepted_candidate
MainWindow.__init__ = _candidate_navigation_init
