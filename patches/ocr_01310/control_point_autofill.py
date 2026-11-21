"""Fill a quality control point from an unambiguous PDF candidate."""

_control_point_previous_lookup = MainWindow._nv_lookup


def _control_point_lookup(self, document_id, number, attempt=0):
    if attempt == 0 and number and document_id in self.project.document_states:
        scoped = workspace.view(self.project, document_id)
        hidden = _requisite_settings(scoped).get('hidden', [])
        if (scoped.header.get('rfi_number') == number
                and not scoped.header.get('control_point')
                and 'control_point' not in hidden):
            points = {candidate.value.strip().upper() for candidate in scoped.candidates
                      if candidate.field == 'control_point' and candidate.value.strip()}
            if len(points) == 1 and points <= {'H', 'W', 'S', 'R'}:
                scoped.header['control_point'] = points.pop()
                workspace.put(self.project, document_id, scoped)
    return _control_point_previous_lookup(self, document_id, number, attempt)


MainWindow._nv_lookup = _control_point_lookup
