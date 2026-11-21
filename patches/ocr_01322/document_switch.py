"""Keep the open page list on the active document when switching PDFs."""

_previous_show_document = MainWindow._show_document


def _show_document_and_collapse_previous(self, document_id, page=1):
    previous = self._current_document_id
    result = _previous_show_document(self, document_id, page)
    expanded = self._expanded_document_id
    if self._current_document_id == document_id and previous != document_id and expanded and expanded != document_id:
        self._expanded_document_id = ''
        for index in range(self.documents_tree.topLevelItemCount()):
            item = self.documents_tree.topLevelItem(index)
            if item.data(0, Qt.ItemDataRole.UserRole)[0] == expanded:
                item.setExpanded(False)
                break
    return result


MainWindow._show_document = _show_document_and_collapse_previous
