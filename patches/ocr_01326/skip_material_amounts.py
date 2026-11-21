"""Keep internal labels for drawing coordinates without collecting RFI amounts."""

from contextvars import ContextVar
from dataclasses import replace

_quantities_before_scan_filter = quantities
_grouped_before_scan_cache = parse_grouped_material_fields
_scan_grouped_results = ContextVar('scan_grouped_results', default=None)


def quantities(text, source):
    if source == 'quantity_rfi':
        return []
    return _quantities_before_scan_filter(text, source)


def parse_grouped_material_fields(document):
    # The base scan and the coordinate fallback read the same page evidence.
    cache = _scan_grouped_results.get()
    if cache is None:
        return _grouped_before_scan_cache(document)
    key = id(document)
    if key not in cache:
        cache[key] = _grouped_before_scan_cache(document)
    return [replace(candidate, evidence=list(candidate.evidence)) for candidate in cache[key]]
