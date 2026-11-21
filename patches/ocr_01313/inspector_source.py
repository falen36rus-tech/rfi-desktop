"""Use the current PDF for the quality inspector and their position."""

_INSPECTOR_PDF_FIELDS = ('inspector', 'inspector_position')
_inspector_previous_common_values = _common_values


def _common_values(row, project):
    values = _inspector_previous_common_values(row, project)
    for field in _INSPECTOR_PDF_FIELDS:
        values.pop(field, None)
    return values


_inspector_previous_lookup = MainWindow._nv_lookup


def _inspector_lookup(self, document_id, number, attempt=0):
    if attempt == 0 and number and document_id in self.project.document_states:
        scoped = workspace.view(self.project, document_id)
        if scoped.header.get('rfi_number') == number:
            state = _common_state(scoped)
            imported = state.get('values', {})
            hidden = _requisite_settings(scoped).get('hidden', [])
            changed = False
            for field in _INSPECTOR_PDF_FIELDS:
                if field in imported:
                    old_value = imported.pop(field)
                    changed = True
                    if scoped.header.get(field) == old_value:
                        scoped.header.pop(field, None)
                        scoped.header_originals.pop(field, None)
                        for candidate in scoped.candidates:
                            if candidate.field == field:
                                candidate.selected = False
                if scoped.header.get(field) or field in hidden:
                    continue
                options = {candidate.value.strip() for candidate in scoped.candidates
                           if candidate.field == field and candidate.value.strip()}
                if len(options) == 1:
                    scoped.header[field] = options.pop()
                    changed = True
            if changed:
                if state:
                    scoped.header[_COMMON_STATE] = json.dumps(state, ensure_ascii=False)
                workspace.put(self.project, document_id, scoped)
                self._mark_dirty()
    return _inspector_previous_lookup(self, document_id, number, attempt)


MainWindow._nv_lookup = _inspector_lookup
