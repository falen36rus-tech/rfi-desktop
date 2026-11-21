"""Suggest missing coordinates for an exact, ordered OD section match."""

_OD_SECTION_SOURCE = 'Справочник участков 1С'


def _suggest_od_section_points(candidates):
    networks = {c.value for c in candidates if c.field == 'network' and c.value}
    if networks - {'OD'}:
        return

    by_field = {}
    section_suffixes = set()
    for candidate in candidates:
        by_field.setdefault(candidate.field, []).append(candidate.value)
        if match := re.fullmatch(r'section_(?:from|to)(__\d+)?', candidate.field):
            section_suffixes.add(match[1] or '')

    for suffix in sorted(section_suffixes):
        labels = [{_section_node(value) for value in by_field.get('section_' + direction + suffix, []) if value}
                  for direction in ('from', 'to')]
        if any(len(side) != 1 for side in labels):
            continue
        pair = tuple(next(iter(side)) for side in labels)
        reference = _OD_1C_SECTION_POINTS.get(pair)
        reversed_pair = reference is None
        if reversed_pair:
            reference = _OD_1C_SECTION_POINTS.get(pair[::-1])
        if reference is None:
            continue

        start, end, row = reference
        values, columns = ((end, start), 'FE') if reversed_pair else ((start, end), 'EF')
        fields = ['section_coordinate_' + direction + suffix for direction in ('from', 'to')]
        readings = [by_field.get(field, []) for field in fields]
        known = [{point for value in readings[index] if (point := _catalog_point(value))}
                 for index in range(2)]
        expected = list(map(_catalog_point, values))
        if any(points - {expected[index]} for index, points in enumerate(known)):
            continue
        if not any(known) and 'OD' not in networks:
            continue

        for index, (field, value) in enumerate(zip(fields, values)):
            if not known[index]:
                reason = f'{_OD_SECTION_SOURCE}, Лист_1!{columns[index]}{row}. Совпала пара участков: {pair[0]} → {pair[1]}.'
                candidates.append(Candidate(field, value, needs_review=True, reason=reason))


_complete_sections_before_1c = complete_supplied_sections


def complete_supplied_sections(candidates, pages):
    _complete_sections_before_1c(candidates, pages)
    _suggest_od_section_points(candidates)

