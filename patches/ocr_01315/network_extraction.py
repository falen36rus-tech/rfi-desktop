from .supplied_fields import supplied_network_candidates

_network_previous_extract_document = extract_document


def extract_document(*args, **kwargs):
    result = _network_previous_extract_document(*args, **kwargs)
    if not result.cancelled:
        result.candidates.extend(supplied_network_candidates(result.document.pages))
    return result
