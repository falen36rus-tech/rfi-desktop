"""Only assess readiness after accepting an RFI and initializing its card."""

_is_ready_before_rfi_gate = _is_ready_document
_lookup_before_ready_gate = MainWindow._nv_lookup
_build_before_ready_gate = MainWindow._build_ui


def _is_ready_document(self, doc):
    if doc.status not in {'ready', 'partial', 'reviewed'} or self._buffer_seen.get(doc.id) is not doc:
        return False
    scoped = workspace.view(self.project, doc.id)
    number = scoped.header.get('rfi_number', '').strip()
    if not _COMPLETE_RFI_NUMBER.fullmatch(number):
        return False
    initialized, saved_number = self._ready_lookup_number.get(doc.id, (None, ''))
    if initialized is not doc or saved_number != number:
        return False
    if (doc.id, number) in self._common_requests:
        return False
    return _is_ready_before_rfi_gate(self, doc)


def _lookup_before_assessing_ready(self, document_id, number, attempt=0):
    doc = self._doc(document_id)
    initialized, saved_number = self._ready_lookup_number.get(document_id, (None, ''))
    if initialized is not doc or saved_number != number:
        self._ready_lookup_number.pop(document_id, None)
    result = _lookup_before_ready_gate(self, document_id, number, attempt)
    if (doc is None or getattr(self, '_editing_header_item', False)
            or (document_id, number) in self._common_requests
            or (selected_profile(doc) != CIVIL and self._common_loading)):
        return result
    scoped = workspace.view(self.project, document_id)
    if scoped.header.get('rfi_number') == number and _COMPLETE_RFI_NUMBER.fullmatch(number):
        self._ready_lookup_number[document_id] = (doc, number)
    self._update_state()
    return result


def _build_with_ready_rfi_gate(self):
    self._ready_lookup_number = {}
    _build_before_ready_gate(self)


MainWindow._nv_lookup = _lookup_before_assessing_ready
MainWindow._build_ui = _build_with_ready_rfi_gate
