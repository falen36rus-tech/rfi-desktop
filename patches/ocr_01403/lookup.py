from .extraction import _pdf_form_identifiers
from .workspace import view as _pdf_lookup_view, put as _pdf_lookup_put

_lookup_before_pdf_identifiers = MainWindow._nv_lookup


def _lookup_with_pdf_identifiers(self, document_id, number, attempt=0):
    result = _lookup_before_pdf_identifiers(self, document_id, number, attempt)
    if document_id not in self.project.document_states or (document_id, number) in self._common_requests:
        return result
    scoped = _pdf_lookup_view(self.project, document_id)
    if scoped.header.get('rfi_number') != number:
        return result
    hidden = _requisite_settings(scoped).get('hidden', [])
    candidates = _pdf_form_identifiers(scoped.documents[0].pages)
    changed = False
    for field in ('rd_code', 'brigade'):
        if scoped.header.get(field) or field in hidden:
            continue
        choices = {candidate.value: candidate for candidate in candidates if candidate.field == field}
        if len(choices) != 1:
            continue
        value, source = next(iter(choices.items()))
        match = next((c for c in scoped.candidates if c.field == field and c.value == value), None)
        if match is None:
            match = source
            scoped.candidates.append(match)
        for candidate in scoped.candidates:
            if candidate.field == field:
                candidate.selected = candidate is match
        scoped.header[field] = value
        scoped.header_reviewed = False
        changed = True
    if changed:
        _pdf_lookup_put(self.project, document_id, scoped)
        if self.project.active_document_id == document_id:
            self._refresh_document_fields()
        self._mark_dirty()
    return result


MainWindow._nv_lookup = _lookup_with_pdf_identifiers
