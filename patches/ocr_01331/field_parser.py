_field_value_before_design_filter = field_value


def field_value(field, text):
    if field == 'quantity_design':
        return None
    return _field_value_before_design_filter(field, text)
