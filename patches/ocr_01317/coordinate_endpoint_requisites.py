"""Display and edit each coordinate endpoint in its own requisite."""


def _coordinate_endpoint_layout(project):
    groups = {}
    for key, _ in _range_previous_coordinate_layout(project):
        direction = _card_coordinate(key)[2]
        groups.setdefault(_range_for_source(key), {})[direction] = key

    fields = set(project.header) | {candidate.field for candidate in project.candidates}
    section_slots = {int(match[1] or 1) for key in fields
                     if (match := _SECTION_REQUISITE_PATTERN.fullmatch(key))}
    range_slots = {tuple(map(int, key.split('__')[1:]))[:1] or (1,) for key in groups}
    for slot in section_slots - {slot[0] for slot in range_slots}:
        groups['coordinate_range' + (f'__{slot}' if slot > 1 else '')] = {}

    hidden = set(_requisite_settings(project).get('hidden', []))
    rows = []
    for group, pair in sorted(groups.items(), key=lambda item: tuple(map(int, item[0].split('__')[1:])) or (1,)):
        slots = group.split('__')[1:]
        suffix = ' ' + '.'.join(slots) if slots else ''
        key_suffix = ''.join(f'__{slot}' for slot in slots)
        prefix = _card_coordinate(next(iter(pair.values())))[1] if pair else 'section_coordinate_'
        project.header.pop(group, None)  # Previously cached combined display value.
        for direction, label in (('from', 'Координаты от'), ('to', 'Координаты до')):
            key = pair.get(direction, prefix + direction + key_suffix)
            if project.header.get('rfi_number') and key not in hidden and group not in hidden:
                project.header.setdefault(key, '')
            rows.append((key, label + suffix))
    return rows


_section_previous_coordinate_layout = _coordinate_endpoint_layout
_card_custom_rows = _range_previous_custom_rows
MainWindow._locate_accepted_candidate = _range_previous_locate


def _separate_coordinate_clipboard_payload(self):
    titles, values, unmapped = _section_previous_payload(self)
    header = self.project.header
    sections, coordinates = {}, {}
    for key, _ in header_layout(self.project):
        if match := _SECTION_REQUISITE_PATTERN.fullmatch(key):
            sections.setdefault(int(match[1] or 1), {})[key] = str(header.get(key) or '')
        elif match := _card_coordinate(key):
            slot, part = int(match[3] or 1), int(match[4] or 1)
            coordinates.setdefault(slot, {}).setdefault(part, {})[match[2]] = _format_coordinate(header.get(key, ''))

    rows = []
    for slot in sorted(sections.keys() | coordinates.keys()):
        section = tuple(sections.get(slot, {}).get(key, '') for key in _section_keys(slot))
        points = [pair for _, pair in sorted(coordinates.get(slot, {}).items()) if any(pair.values())]
        if any(section) or points:
            rows.extend((*section, pair.get('from', ''), pair.get('to', '')) for pair in points or [{}])

    titles[1:2] = ['Участок от', 'Участок до', 'Координаты от', 'Координаты до']
    values[1:2] = ['\n'.join(row[column] for row in rows) for column in range(4)]
    return titles, values, unmapped


MainWindow._nv_payload = _separate_coordinate_clipboard_payload
