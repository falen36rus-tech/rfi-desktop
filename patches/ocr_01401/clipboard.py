_payload_before_cyrillic_t = MainWindow._nv_payload


def _clipboard_with_cyrillic_section_t(self):
    titles, values, unmapped = _payload_before_cyrillic_t(self)
    for label in ('Участок от', 'Участок до'):
        column = titles.index(label)
        values[column] = '\n'.join(_cyrillic_section_t(value) for value in values[column].split('\n'))
    return titles, values, unmapped


MainWindow._nv_payload = _clipboard_with_cyrillic_section_t
