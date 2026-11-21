from .rfi_rules import collapse_checkbox_candidates

_extract_before_checkbox_display = extract_document


def extract_document(*args, **kwargs):
    result = _extract_before_checkbox_display(*args, **kwargs)
    result.candidates = collapse_checkbox_candidates(result.candidates)
    return result
