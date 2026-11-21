_FORM_RFI_LABEL = re.compile(r'^\s*(?:RFI\s*(?:№|No\.?|Number|#)|№\s*RFI)\s*[:：]?\s*', re.I)
_CASE_JOINT = re.compile(r'^\s*футляр\s+стыка\b', re.I)


def _apply_explicit_rfi_number(result):
    from dataclasses import replace
    from .form_parser import _items, _value, parse_form_candidates
    from .models import Candidate

    candidates = {}
    for page in result.document.pages:
        if page.method == 'skipped' or page.kind == 'diagram':
            continue
        height = page.width if (page.rotation + page.ocr_rotation) % 180 else page.height
        items = [item for item in _items(page) if not height or item.box[3] <= height * .90]
        form_page = replace(page, evidence=[item.evidence for item in items])
        for candidate in parse_form_candidates([form_page]):
            if candidate.field == 'rfi_number' and any(_FORM_RFI_LABEL.match(e.text) for e in candidate.evidence):
                candidates.setdefault(candidate.value.casefold(), candidate)
        for item in items:
            if marker := _FORM_RFI_LABEL.match(item.text):
                if value := _value('rfi_number', item.text[marker.end():]):
                    candidates.setdefault(value.casefold(), Candidate('rfi_number', value, [item.evidence]))
    result.candidates = list(candidates.values()) + [c for c in result.candidates if c.field != 'rfi_number']


def _strip_case_joint_metadata(result):
    from .material_fields import split_field

    kept = []
    for candidate in result.candidates:
        parts = split_field(candidate.field)
        if parts and parts[0] == 'material' and (marker := _CASE_JOINT.match(candidate.value)):
            remaining = candidate.value[marker.end():]
            actual_case = re.search(r'\bфутляр\b', remaining, re.I)
            if not actual_case:
                continue
            candidate.original_value = candidate.original_value or candidate.value
            candidate.value = remaining[actual_case.start():].strip()
        kept.append(candidate)
    result.candidates = kept


_extract_before_form_values = extract_document


def extract_document(*args, **kwargs):
    result = _extract_before_form_values(*args, **kwargs)
    if not result.cancelled:
        _apply_explicit_rfi_number(result)
        _strip_case_joint_metadata(result)
    return result
