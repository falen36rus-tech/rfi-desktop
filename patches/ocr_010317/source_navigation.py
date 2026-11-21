from PySide6.QtCore import QItemSelectionModel, QSignalBlocker


_goto_source_before_tree_sync = MainWindow.goto_source


def _goto_source_and_select_page(self):
    source = self._source_evidence[0] if self._source_evidence else None
    _goto_source_before_tree_sync(self)
    if source is None or self._current_document_id != source.document_id:
        return

    tree = self.documents_tree
    roots = [tree.topLevelItem(index) for index in range(tree.topLevelItemCount())]
    for root in roots:
        data = root.data(0, Qt.ItemDataRole.UserRole)
        if not data or data[0] != source.document_id:
            continue
        for index in range(root.childCount()):
            page = root.child(index)
            if tuple(page.data(0, Qt.ItemDataRole.UserRole) or ()) != (source.document_id, source.page):
                continue
            # The viewer is already on the source. Selection must not reopen it.
            with QSignalBlocker(tree):
                for item in roots:
                    item.setExpanded(item is root)
                self._expanded_document_id = source.document_id
                tree.setCurrentItem(page, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
                tree.scrollToItem(page)
            return
        return


MainWindow.goto_source = _goto_source_and_select_page
