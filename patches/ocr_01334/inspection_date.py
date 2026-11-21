"""Normalize a valid PDF date when the operator accepts it."""

from .rfi_rules import date_value, short_date_value

_accept_before_inspection_date_normalization = MainWindow.accept_candidate


def _accept_with_normalized_inspection_date(self):
    index = self.candidates_table.currentRow()
    if 0 <= index < len(self.project.candidates):
        candidate = self.project.candidates[index]
        if candidate.field == 'inspection_date':
            value = date_value(candidate.value)
            if value is None and (short := short_date_value(candidate.value)):
                value = short[:6] + '20' + short[6:]
            if value and value != candidate.value:
                candidate.original_value = candidate.original_value or candidate.value
                candidate.value = value
    return _accept_before_inspection_date_normalization(self)


MainWindow.accept_candidate = _accept_with_normalized_inspection_date
