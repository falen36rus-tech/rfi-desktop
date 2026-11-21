from dataclasses import replace


def _prefer_drawing_coordinates(result):
    from .material_fields import split_field

    drawing_pages = {page.number for page in result.document.pages if page.kind == 'diagram'}
    candidates = result.candidates
    duplicates = set()
    preferred = {}
    for candidate in candidates:
        match = re.fullmatch(r'section_coordinate_(from|to)(?:__\d+)?', candidate.field)
        if not match or not (point := _catalog_point(candidate.value)):
            continue
        direction = 'coordinates_' + match[1]
        for alternative in candidates:
            parts = split_field(alternative.field)
            if alternative.field != 'work_' + direction and (not parts or parts[0] != direction):
                continue
            if _catalog_point(alternative.value) != point:
                continue
            drawing = [item for item in alternative.evidence if item.page in drawing_pages]
            if drawing and id(candidate) not in preferred:
                source = drawing[0]
                evidence = [item for item in drawing
                            if (item.document_id, item.page) == (source.document_id, source.page)]
                preferred[id(candidate)] = replace(candidate, evidence=evidence,
                    reason='Координаты подтверждены схемой для той же точки участка')
            duplicates.add(id(alternative))

    seen = set()
    result.candidates = []
    for candidate in candidates:
        if id(candidate) in duplicates:
            continue
        candidate = preferred.get(id(candidate), candidate)
        parts = split_field(candidate.field)
        is_coordinate = (
            candidate.field.startswith('section_coordinate_')
            or candidate.field in {'work_coordinates_from', 'work_coordinates_to'}
            or (parts and parts[0] in {'coordinates_from', 'coordinates_to'})
        )
        if is_coordinate and candidate.evidence:
            source = next((item for item in candidate.evidence if item.page in drawing_pages), candidate.evidence[0])
            candidate = replace(candidate, evidence=[item for item in candidate.evidence
                                if (item.document_id, item.page) == (source.document_id, source.page)])
        if candidate.field.startswith('section_coordinate_') and (point := _catalog_point(candidate.value)):
            key = candidate.field, point
            if key in seen:
                continue
            seen.add(key)
        result.candidates.append(candidate)


_extract_before_coordinate_priority = extract_document


def extract_document(*args, **kwargs):
    result = _extract_before_coordinate_priority(*args, **kwargs)
    if not result.cancelled:
        _prefer_drawing_coordinates(result)
    return result
