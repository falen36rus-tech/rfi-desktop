"""Match the order of the inspection-location flags in the 1C import."""

_location_columns = (
    ('location_shop', 'Shop/Склад'),
    ('location_site', 'Site/Площадка'),
    ('location_other', 'Other/Другое'),
    ('location_laboratory', 'Laboratory/Лаборатория'),
)
_first_location_column = _CLIPBOARD_COLUMNS.index(_location_columns[0])
_CLIPBOARD_COLUMNS = (
    _CLIPBOARD_COLUMNS[:_first_location_column]
    + _location_columns
    + _CLIPBOARD_COLUMNS[_first_location_column + len(_location_columns):]
)
