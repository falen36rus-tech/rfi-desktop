from .rfi_rules import checkbox_requisite_flags

_extract_before_checkbox_flags = extract_document


def extract_document(*args, **kwargs):
    result = _extract_before_checkbox_flags(*args, **kwargs)
    result.candidates = checkbox_requisite_flags(result.candidates)
    return result
