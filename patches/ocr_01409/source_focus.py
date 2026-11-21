"""Open the highlighted source in the navigable PDF viewer."""

_goto_source_before_focus = MainWindow.goto_source


def _goto_source_with_focus(self):
    _goto_source_before_focus(self)
    if not self._source_evidence:
        return
    source = self._source_evidence[0]
    doc = self._doc(source.document_id)
    if (doc and self._current_document_id == doc.id and self.viewer.document_path == doc.path
            and self.viewer.page_number == source.page):
        self.region_button.setChecked(False)
        self.viewer.focus_evidence()


_init_before_source_focus = MainWindow.__init__


def _init_with_source_focus(self, *args, **kwargs):
    _init_before_source_focus(self, *args, **kwargs)
    for index, percent in enumerate(range(10, 100, 10), start=1):
        self.zoom.insertItem(index, f'{percent}%')

    def reopen_source(item):
        row = item.row()
        if self._loading or self._active_candidate_index != row or not 0 <= row < len(self.project.candidates):
            return
        candidate = self.project.candidates[row]
        if not candidate.evidence:
            return
        source = candidate.evidence[0]
        doc = self._doc(source.document_id)
        if (doc and self.viewer.document_path == doc.path
                and self.viewer.page_number == source.page and self._source_evidence == candidate.evidence):
            self.region_button.setChecked(False)
            boxes = [tuple(e.bbox) for e in candidate.evidence
                     if e.document_id == doc.id and e.page == source.page and e.bbox and len(e.bbox) == 4]
            self.viewer.focus_evidence(boxes)
        else:
            self._candidate_selected()

    self.candidates_table.itemClicked.connect(reopen_source)


MainWindow.goto_source = _goto_source_with_focus
MainWindow.__init__ = _init_with_source_focus

