"""Finish editing a requisite before refreshing it from the RFI lookup."""

from .form_parser import _RFI as _COMPLETE_RFI_NUMBER

_header_change_before_deferred_lookup = MainWindow._header_changed
_lookup_before_deferred_edit = MainWindow._nv_lookup


def _header_change_with_deferred_lookup(self, item):
    previous = getattr(self, '_editing_header_item', False)
    self._editing_header_item = True
    try:
        return _header_change_before_deferred_lookup(self, item)
    finally:
        self._editing_header_item = previous


def _lookup_after_header_edit(self, document_id, number, attempt=0):
    if not getattr(self, '_editing_header_item', False):
        return _lookup_before_deferred_edit(self, document_id, number, attempt)

    project = self.project

    def lookup():
        if self.project is not project or document_id not in project.document_states:
            return
        if workspace.view(project, document_id).header.get('rfi_number') == number:
            self._nv_lookup(document_id, number, attempt)

    QTimer.singleShot(0, self, lookup)


MainWindow._header_changed = _header_change_with_deferred_lookup
MainWindow._nv_lookup = _lookup_after_header_edit


_RFI_PREFIX = re.compile(r'\b[A-Z0-9]{2,}(?:-[A-Z0-9]+)+-RFI\b', re.I)
_RFI_SUFFIX_TEXT = re.compile(r'\d[A-Z0-9]{1,10}\d', re.I)
_RFI_SOURCE_DASHES = str.maketrans('‐‑‒–—−', '------')


def _manual_rfi_number(text, document_name):
    value = re.sub(r'\s*-\s*', '-', text.translate(_RFI_SOURCE_DASHES)).strip().upper()
    if _COMPLETE_RFI_NUMBER.fullmatch(value):
        return value
    prefix = _RFI_PREFIX.search(value)
    if prefix is None:
        return ''
    before = value[:prefix.start()].strip(' .:/-')
    after = value[prefix.end():].strip(' .:/-')
    if bool(before) == bool(after):
        return ''
    digits = before or after
    if re.fullmatch(r'\d{3,}', digits):
        return f'{prefix[0]}-{digits}'
    if _RFI_SUFFIX_TEXT.fullmatch(digits):
        # OCR can insert a letter between handwritten digits. Keep the digits
        # only if the same prefix and all of those digits agree with the label
        # on the file. The filename never supplies a missing digit.
        cleaned = re.sub(r'\D', '', digits)
        expected = f'{prefix[0]}-{cleaned}'
        filename_number = _COMPLETE_RFI_NUMBER.search(document_name)
        if len(cleaned) >= 4 and filename_number and filename_number[0].upper() == expected:
            return expected
    return ''


_apply_region_before_rfi_cleanup = _RequisiteRegionResult.apply


def _apply_normalized_rfi_region(self, result):
    document, number, bbox, field, previous, raw, error = result
    if field != 'rfi_number' or error or not raw:
        return _apply_region_before_rfi_cleanup(self, result)
    value = _manual_rfi_number(raw, document.name)
    if not value or value == raw:
        return _apply_region_before_rfi_cleanup(self, result)
    existing = {id(candidate) for candidate in self.window.project.candidates}
    _apply_region_before_rfi_cleanup(self, (document, number, bbox, field, previous, value, error))
    for candidate in self.window.project.candidates:
        if id(candidate) not in existing and candidate.field == field and candidate.selected and candidate.evidence:
            candidate.evidence[0].text = raw
            break


def _apply_region_with_rfi_cleanup(self, result):
    window = self.window
    previous = getattr(window, '_editing_header_item', False)
    window._editing_header_item = True
    try:
        return _apply_normalized_rfi_region(self, result)
    finally:
        window._editing_header_item = previous


_RequisiteRegionResult.apply = _apply_region_with_rfi_cleanup
