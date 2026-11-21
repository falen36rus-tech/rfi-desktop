from .extraction import _ITP_CATALOG_REASON, _is_work_caption


def _pdf_work_basis(project):
    choices = {c.value: c for c in project.candidates
               if c.field == 'work_name' and c.reason == _ITP_CATALOG_REASON}
    return next(iter(choices.values())) if len(choices) == 1 else None


_common_values_before_itp_basis = _common_values


def _common_values(row, project):
    values = _common_values_before_itp_basis(row, project)
    if candidate := _pdf_work_basis(project):
        values.pop('work_name', None)
    elif _is_work_caption(values.get('work_name', '')):
        values.pop('work_name')
    return values


_lookup_before_itp_basis = MainWindow._nv_lookup


def _lookup_with_itp_basis(self, document_id, number, attempt=0):
    result = _lookup_before_itp_basis(self, document_id, number, attempt)
    if document_id not in self.project.document_states or (document_id, number) in self._common_requests:
        return result
    scoped = workspace.view(self.project, document_id)
    if scoped.header.get('rfi_number') != number or 'work_name' in _requisite_settings(scoped).get('hidden', []):
        return result
    value = scoped.header.get('work_name', '')
    candidate = _pdf_work_basis(scoped)
    if candidate and (not value or _is_work_caption(value)):
        scoped.header['work_name'] = candidate.value
        for option in scoped.candidates:
            if option.field == 'work_name':
                option.selected = option is candidate
        scoped.header_reviewed = False
        workspace.put(self.project, document_id, scoped)
        if self.project.active_document_id == document_id:
            self._refresh_document_fields()
        self._mark_dirty()
    return result


MainWindow._nv_lookup = _lookup_with_itp_basis
