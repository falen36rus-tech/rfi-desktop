_extract_with_brigade = extract_document


def _section_source_key(evidence):
    return evidence.page, tuple(evidence.bbox or ()), evidence.text


def _russian_supplied_sections(candidates, pages):
    from .models import Candidate
    from .supplied_fields import supplied_blocks, _lines, components

    found = {}
    supplied_evidence = set()
    supplied_pages = set()
    for page in pages:
        if page.method == 'skipped':
            continue
        for block in supplied_blocks(page):
            supplied_pages.add(page.number)
            for line, evidence in _lines(page, block):
                supplied_evidence.update(map(_section_source_key, evidence))
                line = re.sub(r'(?<=\d)в(?=\s+координат)', ' в', _section_text(line), flags=re.I)
                matches = list(_section_phrase.finditer(line))
                for index, match in enumerate(matches):
                    if not re.search('[а-яё]', match['label'], re.I):
                        continue
                    pair = _section_nodes(match)
                    end = matches[index + 1].start() if index + 1 < len(matches) else len(line)
                    coordinate_text = line[match.end():end]
                    coordinate_text = re.sub(r'(?<=\d)\s+(?=[\d.,])|(?<=[.,])\s+(?=\d)', '', coordinate_text)
                    coordinate_text = re.sub(r'(?<=\d)[IlІ](?=\s*[А-ЯA-Z]\s*\+)', '1', coordinate_text)
                    pieces = [piece for piece in coordinate_text.split(';') if '+' in piece]
                    points = [components(piece) for piece in pieces]
                    if len(pieces) == 1 and len(points[0]) == 4:
                        points = [points[0][:2], points[0][2:]]
                    previous = found.setdefault(pair, (evidence, [dict(), dict()]))
                    if len(points) == 2:
                        for direction, axes in enumerate(points):
                            if len(axes) == 2 and axes[0].axis != axes[1].axis:
                                value = ' — '.join(axis.value for axis in axes)
                                previous[1][direction].setdefault(value, evidence)

    def is_generic_supplied_section(candidate):
        if not re.fullmatch(r'section(?:_(?:from|to))?(?:__\d+)?', candidate.field):
            return False
        return any(
            _section_source_key(evidence) in supplied_evidence
            or (evidence.page in supplied_pages
                and re.search(r'\bon\s+the\s+section\b', evidence.text, re.I))
            for evidence in candidate.evidence
        )

    if not found:
        return [c for c in candidates if not is_generic_supplied_section(c)]

    sections = []
    for number, (pair, (evidence, coordinates)) in enumerate(found.items(), 1):
        suffix = f'__{number}' if number > 1 else ''
        sources = list(evidence)
        for candidate in candidates:
            if candidate.field == 'section' and _section_pair(candidate.value) == pair:
                sources.extend(item for item in candidate.evidence
                               if item not in sources and _section_source_key(item) not in supplied_evidence)
        reason = 'Границы участка из русской строки графы «Поставляемый материал»'
        for field, value in zip(('section_from', 'section_to'), pair):
            sections.append(Candidate(field + suffix, value, sources, True, reason))
        for field, options in zip(('section_coordinate_from', 'section_coordinate_to'), coordinates):
            for value, coordinate_evidence in options.items():
                sections.append(Candidate(field + suffix, value, list(coordinate_evidence), True,
                                          'Координаты из той же русской строки, что и границы участка'))
    return sections + [
        c for c in candidates
        if not re.fullmatch(r'section(?:_(?:from|to))?(?:__\d+)?', c.field)
        and not (len(found) > 1 and c.field in {'work_coordinates_from', 'work_coordinates_to'})
    ]


def extract_document(*args, **kwargs):
    result = _extract_with_brigade(*args, **kwargs)
    if not result.cancelled:
        result.candidates = _russian_supplied_sections(result.candidates, result.document.pages)
    return result
