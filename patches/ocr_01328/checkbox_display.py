"""Keep checkbox choices readable and reserve binary flags for interchange."""

_CHECKBOX_DISPLAY_LABELS = {
    'control_point': 'Точка контроля качества',
    'inspection_location': 'Место осмотра',
}
_CHECKBOX_FLAG_FIELDS = {key for options in CHECKBOX_REQUISITES.values() for key, _, _ in options}
_CHECKBOX_NO_MARKS = 'Нет отметок'
_CHECKBOX_PDF_REASON = 'Отметки распознаны на форме PDF'


def parse_checkbox_display(field, text):
    text = str(text or '').strip()
    if not text:
        return None
    if text.casefold() == _CHECKBOX_NO_MARKS.casefold():
        return set()
    options = CHECKBOX_REQUISITES[field]
    labels = {token.strip().casefold(): value for _, label, value in options
              for token in (*label.split('/'), value)}
    if field == 'control_point':
        labels['н'] = 'H'
        parts = re.split(r'[,;/\s]+', text.casefold())
    else:
        parts = re.split(r'\s*[,;/\n]\s*', text.casefold())
    parts = [part.strip() for part in parts if part.strip()]
    if not parts or any(part not in labels for part in parts):
        return None
    return {labels[part] for part in parts}


def format_checkbox_display(field, values):
    return ', '.join(value for _, _, value in CHECKBOX_REQUISITES[field] if value in values) or _CHECKBOX_NO_MARKS


def collapse_checkbox_candidates(candidates):
    flags = [candidate for candidate in candidates if candidate.field in _CHECKBOX_FLAG_FIELDS]
    if not flags:
        return candidates
    output = [candidate for candidate in candidates if candidate.field not in _CHECKBOX_FLAG_FIELDS]
    for field, options in CHECKBOX_REQUISITES.items():
        values = {key: value for key, _, value in options}
        group = [candidate for candidate in flags if candidate.field in values]
        if not group or any(candidate.value not in {'0', '1'} for candidate in group):
            continue
        if any(len({candidate.value for candidate in group if candidate.field == key}) > 1 for key in values):
            continue
        marked = [candidate for candidate in group if candidate.value == '1']
        active = {values[candidate.field] for candidate in marked}
        evidence = []
        for candidate in marked or group:
            for item in candidate.evidence:
                if item not in evidence:
                    evidence.append(item)
        output.append(Candidate(field, format_checkbox_display(field, active), evidence,
                                needs_review=any(c.needs_review for c in group),
                                reason=_CHECKBOX_PDF_REASON if evidence else '',
                                selected=all(c.selected for c in marked or group)))
    return output
