from .contractor import _BLUE_FIELDS, contractor_candidates

_civil_form_before_contractor = apply_civil_form


def apply_civil_form(result, engine=None, cancel_event=None):
    candidates = [c for c in _civil_form_before_contractor(result, engine, cancel_event)
                  if c.field not in _BLUE_FIELDS]
    pages = [p for p in result.document.pages if p.method not in {'skipped', 'error'} and p.kind != 'diagram']
    try:
        candidates.extend(contractor_candidates(result.document, pages, engine, cancel_event, _page_items, _printed_date))
    except (OSError, ValueError, RuntimeError):
        pass
    return sorted(candidates, key=lambda c: CIVIL_CARD.index('rd_code' if c.field.startswith('rd_code__') else c.field))
