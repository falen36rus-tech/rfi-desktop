"""Route accepted coordinates to the endpoint that the card displays."""


def _canonical_endpoint(key):
    match = _card_coordinate(key)
    if match is None:
        return None
    return 'section_coordinate_' + match[2] + ''.join(f'__{slot}' for slot in match.groups()[2:] if slot)


_accepted_endpoint_previous_layout = _section_previous_coordinate_layout


def _accepted_endpoint_layout(project):
    aliases = {}
    hidden = _requisite_settings(project).get('hidden', [])
    for field, value in project.header.items():
        target = _canonical_endpoint(field)
        if target and field != target and value and target not in hidden:
            aliases.setdefault(target, {})[field] = _format_coordinate(value)
    for target, sources in aliases.items():
        if not project.header.get(target) and len(set(sources.values())) == 1:
            project.header[target] = next(iter(sources.values()))
            for source in sources:
                project.header.pop(source, None)
                original = project.header_originals.pop(source, None)
                if original:
                    project.header_originals.setdefault(target, original)
            for candidate in project.candidates:
                if candidate.field in sources and candidate.selected and _format_coordinate(candidate.value) == project.header[target]:
                    candidate.field = target
    return _accepted_endpoint_previous_layout(project)


_section_previous_coordinate_layout = _accepted_endpoint_layout

_accepted_endpoint_previous_accept = MainWindow.accept_candidate


def _accepted_endpoint_accept(self):
    index = self.candidates_table.currentRow()
    if not 0 <= index < len(self.project.candidates):
        return _accepted_endpoint_previous_accept(self)
    candidate = self.project.candidates[index]
    source = candidate.field
    target = _canonical_endpoint(source)
    if target is None:
        return _accepted_endpoint_previous_accept(self)

    candidate.field = target
    result = _accepted_endpoint_previous_accept(self)
    if not candidate.selected or self.project.header.get(target) != candidate.value:
        candidate.field = source
        return result

    for field in list(self.project.header):
        if field != target and _canonical_endpoint(field) == target:
            self.project.header.pop(field, None)
            self.project.header_originals.pop(field, None)
    for alternative in self.project.candidates:
        if alternative is not candidate and _canonical_endpoint(alternative.field) == target:
            alternative.selected = False
    self._refresh_document_fields()
    for row, option in enumerate(self.project.candidates):
        if option is candidate:
            self.candidates_table.selectRow(row)
            self._locate_accepted_candidate()
            break
    return result


MainWindow.accept_candidate = _accepted_endpoint_accept

_section_fallback_previous_lookup = MainWindow._nv_lookup


def _section_fallback_lookup(self, document_id, number, attempt=0):
    if attempt == 0 and number and document_id in self.project.document_states:
        scoped = workspace.view(self.project, document_id)
        if scoped.header.get('rfi_number') == number:
            from .extraction import complete_supplied_sections
            complete_supplied_sections(scoped.candidates, [page for document in scoped.documents for page in document.pages])
            workspace.put(self.project, document_id, scoped)
    return _section_fallback_previous_lookup(self, document_id, number, attempt)


MainWindow._nv_lookup = _section_fallback_lookup
