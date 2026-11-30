"""Hide fixed network inspection fields while retaining their 1C columns."""

_NETWORK_FIXED_FLAGS = {'control_h', 'location_site'}
_NETWORK_FIXED_FIELDS = set(CHECKBOX_REQUISITES) | _CHECKBOX_FLAG_FIELDS
_NETWORK_FIXED_LABELS = set(_CHECKBOX_DISPLAY_LABELS.values()) | {
    title for options in CHECKBOX_REQUISITES.values() for _, title, _ in options
}
_NETWORK_CLIPBOARD_FLAGS = {
    title: str(int(field in _NETWORK_FIXED_FLAGS))
    for options in CHECKBOX_REQUISITES.values() for field, title, _ in options
}


def _is_fixed_network_field(field, label=''):
    return field.split('__', 1)[0] in _NETWORK_FIXED_FIELDS or _requisite_family(label) in _NETWORK_FIXED_LABELS


def _hide_fixed_network_rows(project, rows):
    if _civil_project(project):
        return rows
    return [(field, label) for field, label in rows if not _is_fixed_network_field(field, label)]


_network_previous_rows = _all_requisite_rows
_network_previous_layout = header_layout
_network_previous_candidates = MainWindow._populate_candidates
_network_previous_payload = MainWindow._nv_payload


def _all_requisite_rows(project):
    return _hide_fixed_network_rows(project, _network_previous_rows(project))


def header_layout(project):
    return _hide_fixed_network_rows(project, _network_previous_layout(project))


def _populate_without_fixed_network_candidates(self):
    if not _civil_project(self.project):
        custom = _requisite_settings(self.project).get('custom', {})
        self.project.candidates[:] = [
            candidate for candidate in self.project.candidates
            if not _is_fixed_network_field(candidate.field, custom.get(candidate.field, ''))
        ]
    return _network_previous_candidates(self)


def _payload_with_fixed_network_flags(self):
    titles, values, unmapped = _network_previous_payload(self)
    if _civil_project(self.project):
        return titles, values, unmapped
    return titles, [_NETWORK_CLIPBOARD_FLAGS.get(title, value) for title, value in zip(titles, values)], unmapped


MainWindow._populate_candidates = _populate_without_fixed_network_candidates
MainWindow._nv_payload = _payload_with_fixed_network_flags
