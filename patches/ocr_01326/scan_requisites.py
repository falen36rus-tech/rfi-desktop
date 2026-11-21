"""Keep section evidence while dropping material-specific extraction output."""

from .material_fields import split_field as _scan_split_field
from .material_groups import _scan_grouped_results

_EXCLUDED_SCAN_FIELDS = {'material', 'material_size', 'material_unit', 'unit', 'quantity_rfi'}


def _keep_scanned_requisite(candidate):
    return candidate.field.split('__', 1)[0] not in _EXCLUDED_SCAN_FIELDS


def _skip_material_tables(page):
    return True


def _reconcile_listed_materials(result):
    # This second pass was used only to rebuild the material list and its volumes.
    return None


_coordinate_catalog_reconcile = _reconcile_catalog


def _reconcile_catalog(result, path):
    # The same workbook still supports coordinate and section reconciliation.
    result.candidates = [c for c in result.candidates if _keep_scanned_requisite(c)]
    return _coordinate_catalog_reconcile(result, path)


def _unique_unlabelled_coordinate_groups(result):
    # Once the material columns are gone, two groups with the same complete
    # endpoints are the same proposal. Keep incomplete and distinct ranges.
    groups = {}
    for candidate in result.candidates:
        parts = _scan_split_field(candidate.field)
        if parts and parts[0] in {'coordinates_from', 'coordinates_to'}:
            groups.setdefault(parts[1:], {}).setdefault(parts[0], []).append(candidate)

    drawing_pages = {page.number for page in result.document.pages if page.kind == 'diagram'}
    seen = {}
    redundant = set()
    for endpoints in groups.values():
        if len(endpoints) != 2:
            continue
        start, end = (endpoints[key] for key in ('coordinates_from', 'coordinates_to'))
        fingerprint = tuple(frozenset(_catalog_point(c.value) for c in side) for side in (start, end))
        if any(None in side for side in fingerprint):
            continue
        current = start + end
        score = sum(any(item.page in drawing_pages for item in c.evidence) for c in current)
        previous = seen.get(fingerprint)
        if previous is None or score > previous[0]:
            if previous is not None:
                redundant.update(map(id, previous[1]))
            seen[fingerprint] = score, current
        else:
            redundant.update(map(id, current))

    return [c for c in result.candidates if id(c) not in redundant]


_extract_without_material_columns = extract_document


def extract_document(*args, **kwargs):
    token = _scan_grouped_results.set({})
    try:
        result = _extract_without_material_columns(*args, **kwargs)
    finally:
        _scan_grouped_results.reset(token)
    result.candidates = [c for c in _unique_unlabelled_coordinate_groups(result) if _keep_scanned_requisite(c)]
    return result

