from .supplied_fields import NETWORK_NAMES, supplied_network_candidates

_NETWORK_CARD_FIELDS = {'network_name': 'Наименование сети', 'network': 'Сеть'}
_CARD_LABELS.update(_NETWORK_CARD_FIELDS)
HEADER_FIELDS.update(_NETWORK_CARD_FIELDS)
_RFI_CLIPBOARD_COLUMNS += tuple(_NETWORK_CARD_FIELDS.items())

_network_previous_lookup = MainWindow._nv_lookup


def _network_lookup(self, document_id, number, attempt=0):
    if attempt == 0 and number and document_id in self.project.document_states:
        scoped = workspace.view(self.project, document_id)
        if scoped.header.get('rfi_number') == number:
            if not any(c.field in _NETWORK_CARD_FIELDS for c in scoped.candidates):
                for document in scoped.documents:
                    scoped.candidates.extend(supplied_network_candidates(document.pages))
            codes = {c.value for c in scoped.candidates if c.field == 'network' and c.value in NETWORK_NAMES}
            if len(codes) == 1:
                code = codes.pop()
                pair = {'network_name': NETWORK_NAMES[code], 'network': code}
                hidden = _requisite_settings(scoped).get('hidden', [])
                if all(scoped.header.get(field) in (None, '', value) for field, value in pair.items()):
                    for field, value in pair.items():
                        if field not in hidden:
                            scoped.header[field] = value
            workspace.put(self.project, document_id, scoped)
    return _network_previous_lookup(self, document_id, number, attempt)


MainWindow._nv_lookup = _network_lookup

_network_previous_accept = MainWindow.accept_candidate


def _network_accept(self):
    index = self.candidates_table.currentRow()
    candidate = self.project.candidates[index] if 0 <= index < len(self.project.candidates) else None
    result = _network_previous_accept(self)
    if candidate is None or candidate.field not in _NETWORK_CARD_FIELDS or not candidate.selected:
        return result

    code = (candidate.value if candidate.field == 'network' else
            next((key for key, name in NETWORK_NAMES.items() if name == candidate.value), ''))
    if code in NETWORK_NAMES:
        other = 'network_name' if candidate.field == 'network' else 'network'
        value = NETWORK_NAMES[code] if other == 'network_name' else code
        if other not in _requisite_settings(self.project).get('hidden', []):
            self.project.header[other] = value
            self.project.header_originals[other] = value
            for option in self.project.candidates:
                if option.field == other:
                    option.selected = option.value == value
                    option.needs_review = False
            self._refresh_document_fields()
            self._mark_dirty()
    return result


MainWindow.accept_candidate = _network_accept
