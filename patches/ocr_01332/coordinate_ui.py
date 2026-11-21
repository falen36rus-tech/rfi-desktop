from .extraction import (
    _coordinate_with_reference, _load_section_reference_search, _reference_points_for_network,
)

_coordinate_format_before_reference = _format_coordinate


def _format_coordinate(value):
    text = _coordinate_format_before_reference(value)
    if re.match(r'^\s*\d+\s*[Аа]\s*\+', str(value or '')):
        return re.sub(r'^(\d+)A(?=\+)', r'\1А', text)
    return text


def _format_workspace_coordinates(project):
    fields = [key for key, value in project.header.items() if value and _coordinate_field(key)]
    candidates = [c for c in project.candidates if c.value and _coordinate_field(c.field)]
    if not fields and not candidates:
        return
    reference = _load_section_reference_search()
    networks = {project.header['network']} if project.header.get('network') else {
        c.value for c in project.candidates if c.field == 'network' and c.value
    }
    known = _reference_points_for_network(reference[1], networks) if reference is not None else None
    for key in fields:
        project.header[key] = _coordinate_with_reference(project.header[key], known) if reference else _format_coordinate(project.header[key])
    for candidate in candidates:
        candidate.value = _coordinate_with_reference(candidate.value, known) if reference else _format_coordinate(candidate.value)


_header_layout_before_reference_coordinates = header_layout


def header_layout(project):
    rows = _header_layout_before_reference_coordinates(project)
    _format_workspace_coordinates(project)
    return rows


_header_changed_before_reference_coordinates = MainWindow._header_changed


def _header_changed_with_reference_coordinates(self, item):
    _header_changed_before_reference_coordinates(self, item)
    if self._loading or item.column() != 1:
        return
    label = self.header_table.item(item.row(), 0)
    key = label.data(Qt.ItemDataRole.UserRole) if label else ''
    if _coordinate_field(key) and key in self.project.header:
        _format_workspace_coordinates(self.project)
        with QSignalBlocker(self.header_table):
            item.setText(self.project.header[key])


MainWindow._header_changed = _header_changed_with_reference_coordinates
