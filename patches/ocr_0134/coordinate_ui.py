from .coordinate_format import coordinate_field as _coordinate_field, format_coordinate as _format_coordinate


def _format_workspace_coordinates(project):
    for key in list(project.header):
        if _coordinate_field(key):
            project.header[key] = _format_coordinate(project.header[key])
    for candidate in project.candidates:
        if _coordinate_field(candidate.field):
            # Evidence text/boxes and original_value retain the source spelling.
            candidate.value = _format_coordinate(candidate.value)


_coordinate_previous_populate_header = MainWindow._populate_header
def _coordinate_populate_header(self):
    _format_workspace_coordinates(self.project)
    return _coordinate_previous_populate_header(self)
MainWindow._populate_header = _coordinate_populate_header

_coordinate_previous_populate_candidates = MainWindow._populate_candidates
def _coordinate_populate_candidates(self):
    _format_workspace_coordinates(self.project)
    return _coordinate_previous_populate_candidates(self)
MainWindow._populate_candidates = _coordinate_populate_candidates

_coordinate_previous_common_values = _common_values
def _common_values(row, project):
    return {key: _format_coordinate(value) if _coordinate_field(key) else value
            for key, value in _coordinate_previous_common_values(row, project).items()}

_coordinate_previous_header_changed = MainWindow._header_changed
def _coordinate_header_changed(self, item):
    _coordinate_previous_header_changed(self, item)
    if self._loading or item.column() != 1:
        return
    label = self.header_table.item(item.row(), 0)
    key = label.data(Qt.ItemDataRole.UserRole) if label else ''
    if key and _coordinate_field(key) and key in self.project.header:
        normalized = _format_coordinate(self.project.header[key])
        self.project.header[key] = normalized
        with QSignalBlocker(self.header_table):
            item.setText(normalized)
MainWindow._header_changed = _coordinate_header_changed
