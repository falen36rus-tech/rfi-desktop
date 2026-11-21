"""Keep PDF navigation available while OCR replaces a document's results."""


_set_busy_before_repeat_navigation = MainWindow._set_busy


def _set_busy_with_repeat_navigation(self, busy):
    _set_busy_before_repeat_navigation(self, busy)
    if busy and self._reprocess_document_id and isinstance(self._worker, ExtractionWorker):
        self.documents_tree.setEnabled(True)


MainWindow._set_busy = _set_busy_with_repeat_navigation
