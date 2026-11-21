from .extraction import _OD_SECTION_SOURCE

_populate_candidates_before_od_reference = MainWindow._populate_candidates


def _populate_candidates_with_od_reference(self):
    _populate_candidates_before_od_reference(self)
    for row, candidate in enumerate(self.project.candidates):
        if candidate.reason.startswith(_OD_SECTION_SOURCE + ','):
            source = self.candidates_table.item(row, 3)
            source.setText(_OD_SECTION_SOURCE)
            source.setToolTip(candidate.reason)


MainWindow._populate_candidates = _populate_candidates_with_od_reference
