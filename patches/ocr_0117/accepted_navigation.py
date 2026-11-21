_accept_before_requisite_navigation = MainWindow.accept_candidate


def _accept_and_show_requisite(self):
    index = self.candidates_table.currentRow()
    candidate = self.project.candidates[index] if 0 <= index < len(self.project.candidates) else None
    _accept_before_requisite_navigation(self)
    if candidate is None or not candidate.selected:
        return

    table = self.header_table
    for row in range(table.rowCount()):
        label = table.item(row, 0)
        if label is None or label.data(Qt.ItemDataRole.UserRole) != candidate.field:
            continue
        value = table.item(row, 1)
        if value is not None:
            with QSignalBlocker(table):
                table.setCurrentItem(value, QItemSelectionModel.SelectionFlag.ClearAndSelect
                                     | QItemSelectionModel.SelectionFlag.Rows)
                table.scrollToItem(value, QAbstractItemView.ScrollHint.PositionAtCenter)
        return


MainWindow.accept_candidate = _accept_and_show_requisite
