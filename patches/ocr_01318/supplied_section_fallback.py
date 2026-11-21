"""Read English section lines when the Russian section parser found none."""
from .supplied_fields import _network_cell_lines, components
from .form_parser import _items, _without_overlay_duplicates

_fallback_node = rf'(?:{_node}|\d+\s*-?\s*[A-ZА-ЯЁ]+)'
_english_supplied_section = re.compile(
    rf'\bsection\s*[:№]?\s*(?:from\s+)?(?P<start>{_fallback_node})'
    rf'\s*(?:-|\bto\b)\s*(?P<end>{_fallback_node})\s+in\s+coordinates?\s*[:.]?', re.I)


def add_supplied_section_fallback(candidates, pages):
    if any(re.fullmatch(r'section_(?:from|to)(?:__\d+)?', c.field) for c in candidates):
        return

    found = {}
    for lines in _network_cell_lines(pages):
        for line, evidence in lines:
            text = _section_text(line)
            match = _english_supplied_section.search(text)
            if match is None:
                continue
            pair = _section_nodes(match)
            _, points = found.setdefault(pair, (evidence, ({}, {})))
            coordinate_text = re.sub(r'(?<=\d)\s+(?=[\d.,])|(?<=[.,])\s+(?=\d)', '', text[match.end():])
            axes = components(coordinate_text)
            if len(axes) == 4:
                for index, offset in enumerate((0, 2)):
                    start, end = axes[offset:offset + 2]
                    if start.axis != end.axis:
                        points[index].setdefault(' — '.join((start.value, end.value)), evidence)

    for slot, (pair, (evidence, points)) in enumerate(found.items(), 1):
        suffix = f'__{slot}' if slot > 1 else ''
        for direction, node, options in zip(('from', 'to'), pair, points):
            candidates.append(Candidate('section_' + direction + suffix, node, list(evidence), True,
                                        'Участок из блока «Поставляемый материал, № тэга»'))
            for value, source in options.items():
                candidates.append(Candidate('section_coordinate_' + direction + suffix, value, list(source), True,
                                            'Координаты из той же строки, что и участок'))


def _drawing_section_nodes(pages):
    nodes = {}
    for page in pages:
        if page.kind != 'diagram' or page.method == 'skipped':
            continue
        items = _without_overlay_duplicates(_items(page))
        points = []
        for item in items:
            # The drawing OCR can read Б as 5. Use this spelling only to match
            # an entire pair of axes to coordinates already read from the form.
            text = re.sub(r'(?<!\w)(\d{2})5(?=\s*\+)', r'\1Б', item.text)
            if components(text):
                points.append((item, text))

        for label in items:
            name = _section_text(label.text).strip(' .:;')
            if not re.fullmatch(_fallback_node, name, re.I):
                continue
            left, top, right, bottom = label.box
            height = bottom - top
            near = [(item, text) for item, text in points
                    if top + height * .5 <= item.box[1] <= bottom + height * 3
                    and min(right, item.box[2]) > max(left, item.box[0])]
            near.sort(key=lambda pair: (pair[0].box[1], pair[0].box[0]))
            point = _catalog_point(' '.join(text for _, text in near))
            if point:
                nodes.setdefault(point, {}).setdefault(_section_node(name), [label.evidence, *(item.evidence for item, _ in near)])
    return nodes


def complete_supplied_sections(candidates, pages):
    add_supplied_section_fallback(candidates, pages)
    points = {}
    for candidate in candidates:
        if candidate.field.startswith('section_coordinate_') and (point := _catalog_point(candidate.value)):
            field = candidate.field.replace('section_coordinate_', 'section_', 1)
            points.setdefault(field, set()).add(point)
    if not points:
        return

    drawing_nodes = _drawing_section_nodes(pages)
    for candidate in candidates:
        section_points = points.get(candidate.field, set())
        if candidate.selected or len(section_points) != 1:
            continue
        matches = drawing_nodes.get(next(iter(section_points)), {})
        if len(matches) == 1:
            candidate.value, candidate.evidence = next(iter(matches.items()))
            candidate.reason = 'Подпись участка на схеме совпадает с координатами из RFI'


_section_fallback_previous_extract = extract_document


def extract_document(*args, **kwargs):
    result = _section_fallback_previous_extract(*args, **kwargs)
    if not result.cancelled:
        complete_supplied_sections(result.candidates, result.document.pages)
    return result
