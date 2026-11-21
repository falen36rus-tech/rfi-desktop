"""Show and copy the section endpoints alongside their coordinate ranges."""

_SECTION_REQUISITE_LABELS = {'section_from': 'Участок от', 'section_to': 'Участок до'}
HEADER_FIELDS.update(_SECTION_REQUISITE_LABELS)
_SECTION_REQUISITE_PATTERN = re.compile(r'section_(?:from|to)(?:__(\d+))?')

_section_previous_card_field = _card_field


def _card_field(key):
    return _section_previous_card_field(key) or bool(_SECTION_REQUISITE_PATTERN.fullmatch(key))


_section_previous_coordinate_layout = _card_coordinate_layout


def _card_coordinate_layout(project):
    ranges = {}
    for key, label in _section_previous_coordinate_layout(project):
        slot = int(key.split('__')[1]) if '__' in key else 1
        ranges.setdefault(slot, []).append((key, label))
    fields = set(project.header) | {candidate.field for candidate in project.candidates}
    slots = set(ranges) | {int(match[1] or 1) for key in fields
                           if (match := _SECTION_REQUISITE_PATTERN.fullmatch(key))}
    hidden = _requisite_settings(project).get('hidden', [])
    rows = []
    for slot in sorted(slots):
        suffix = f' {slot}' if slot > 1 else ''
        for key, label in zip(_section_keys(slot), _SECTION_REQUISITE_LABELS.values()):
            if project.header.get('rfi_number') and key not in hidden:
                project.header.setdefault(key, '')
            rows.append((key, label + suffix))
        rows.extend(ranges.get(slot, []))
    return rows


_section_previous_payload = MainWindow._nv_payload


def _section_clipboard_payload(self):
    titles, values, unmapped = _section_previous_payload(self)
    slots = {}
    for key, _ in header_layout(self.project):
        if key.split('__', 1)[0] not in {'section_from', 'section_to', 'coordinate_range'}:
            continue
        slot = int(key.split('__')[1]) if '__' in key else 1
        slots.setdefault(slot, {})[key] = str(self.project.header.get(key) or '')

    sections = []
    for slot, fields in sorted(slots.items()):
        first, last = _section_keys(slot)
        coordinates = [value for key, value in fields.items() if key.startswith('coordinate_range') and value]
        if any(fields.values()):
            sections.extend((fields.get(first, ''), fields.get(last, ''), point) for point in coordinates or [''])

    start, end, coordinates = ('\n'.join(row[column] for row in sections) for column in range(3))
    titles[1:1] = list(_SECTION_REQUISITE_LABELS.values())
    values[1:2] = [start, end, coordinates]
    return titles, values, unmapped


MainWindow._nv_payload = _section_clipboard_payload
