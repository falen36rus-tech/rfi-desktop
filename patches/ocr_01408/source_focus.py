"""Open the highlighted source as a fitted, stationary preview."""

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
    viewer = self.viewer
    button = QPushButton('Вся страница', self)
    layout = viewer.parentWidget().layout()
    layout.insertWidget(layout.indexOf(viewer) + 1, button)
    button.hide()
    button.clicked.connect(viewer.show_full_page)
    viewer.source_focus_changed.connect(button.setVisible)
    viewer.source_focus_changed.connect(self.zoom.setDisabled)

    def reopen_source(item):
        if viewer._source_focus is None and item.row() == self.candidates_table.currentRow():
            self._candidate_selected()

    self.candidates_table.itemClicked.connect(reopen_source)


MainWindow.goto_source = _goto_source_with_focus
MainWindow.__init__ = _init_with_source_focus

