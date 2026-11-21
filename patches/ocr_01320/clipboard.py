"""Copy every visible value into its existing 1C clipboard column."""

_CLIPBOARD_SECTION_COLUMNS = (
    ('section_from', 'Участок от'),
    ('section_to', 'Участок до'),
    ('section_coordinate_from', 'Координаты от'),
    ('section_coordinate_to', 'Координаты до'),
)
_CLIPBOARD_COLUMNS = _RFI_CLIPBOARD_COLUMNS[:1] + _CLIPBOARD_SECTION_COLUMNS + _RFI_CLIPBOARD_COLUMNS[2:]
_CLIPBOARD_FIELDS_BY_LABEL = {label: field for field, label in _CLIPBOARD_COLUMNS}


def _copy_visible_requisites_payload(self):
    header = self.project.header
    columns = {}
    section_fields = tuple(field for field, _ in _CLIPBOARD_SECTION_COLUMNS)
    section_slots = {}
    for key, label in header_layout(self.project):
        value = str(header.get(key) or '')
        family = _requisite_family(label)
        field = _CLIPBOARD_FIELDS_BY_LABEL.get(family)
        if not value or field is None or field == 'discipline':
            continue
        if field not in section_fields:
            columns.setdefault(field, []).append(value)
            continue

        position = label[len(family):].strip().split('.')
        slot = int(position[0] or 1)
        part = int(position[1]) if len(position) > 1 else 1
        points = section_slots.setdefault(slot, {})
        points.setdefault(part, {}).setdefault(field, []).append(value)

    for _, parts in sorted(section_slots.items()):
        first = parts.get(1, {})
        for _, fields in sorted(parts.items()):
            count = max(map(len, fields.values()))
            for index in range(count):
                for field in section_fields:
                    options = fields.get(field, first.get(field, []) if field in section_fields[:2] else [])
                    value = options[index] if index < len(options) else ''
                    if not value and len(options) == 1 and field in section_fields[:2]:
                        value = options[0]
                    columns.setdefault(field, []).append(value)

    titles = [label for _, label in _CLIPBOARD_COLUMNS]
    values = ['NVK' if field == 'discipline' else '\n'.join(columns.get(field, []))
              for field, _ in _CLIPBOARD_COLUMNS]
    return titles, values, []


MainWindow._nv_payload = _copy_visible_requisites_payload
