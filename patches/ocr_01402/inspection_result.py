"""Encode the inspection result for the 1C clipboard."""

_INSPECTION_RESULT_CODES = {
    'принять': 'И',
    'принято': 'И',
    '√': 'И',
    '✓': 'И',
    'отклонить': 'Л',
    'отклонено': 'Л',
    'x': 'Л',
    'х': 'Л',
    '×': 'Л',
    'принять с комментариями': 'К',
    'принято с комментариями': 'К',
    'отмена': 'О',
    'отменить': 'О',
    'отменено': 'О',
}

_payload_before_inspection_result_codes = MainWindow._nv_payload


def _clipboard_with_inspection_result_code(self):
    titles, values, unmapped = _payload_before_inspection_result_codes(self)
    column = titles.index('Заключение осмотра')
    value = values[column]
    normalized = ' '.join(value.casefold().split())
    values[column] = _INSPECTION_RESULT_CODES.get(normalized, value)
    return titles, values, unmapped


MainWindow._nv_payload = _clipboard_with_inspection_result_code
