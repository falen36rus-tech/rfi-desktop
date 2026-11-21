_field_value_before_scan_filter = field_value


def field_value(field, text):
    if field == 'quantity_rfi':
        return None
    return _field_value_before_scan_filter(field, text)
