"""Export coordinate endpoints as two separate 1C clipboard columns."""


def _coordinate_endpoints_clipboard_payload(self):
    titles, values, unmapped = _section_previous_payload(self)
    header = self.project.header
    slots = {}
    for key, _ in header_layout(self.project):
        base, _, suffix = key.partition('__')
        if base not in {'section_from', 'section_to', 'coordinate_range'}:
            continue
        slot = int(suffix.split('__', 1)[0]) if suffix else 1
        slots.setdefault(slot, []).append(key)

    rows = []
    for slot, keys in sorted(slots.items()):
        section = tuple(str(header.get(key) or '') if key in keys else '' for key in _section_keys(slot))
        coordinates = []
        for key in keys:
            if key.startswith('coordinate_range'):
                source_keys = _range_source_keys(self, key)
                pair = tuple(_format_coordinate(header.get(source, '')) for source in source_keys)
                if any(pair):
                    coordinates.append(pair)
        if any(section) or coordinates:
            rows.extend((*section, *pair) for pair in coordinates or [('', '')])

    titles[1:2] = ['Участок от', 'Участок до', 'Координаты от', 'Координаты до']
    values[1:2] = ['\n'.join(row[column] for row in rows) for column in range(4)]
    return titles, values, unmapped


MainWindow._nv_payload = _coordinate_endpoints_clipboard_payload
