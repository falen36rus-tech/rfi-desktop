from dataclasses import replace


def _is_legacy_section(key):
    return bool(re.fullmatch(r'section(?:__\d+)?', key))


def _section_keys(number):
    suffix = f'__{number}' if number > 1 else ''
    return 'section_from' + suffix, 'section_to' + suffix


def _russian_section_evidence(evidence, pair):
    matching = []
    for item in evidence:
        if item not in matching and any(found == pair and russian for found, russian in _section_lines(item.text)):
            matching.append(item)
    return matching


def _merge_split_sections(project, russian_sources):
    groups = {}
    for candidate in project.candidates:
        match = re.fullmatch(r'section_(from|to)(?:__(\d+))?', candidate.field)
        if match:
            candidate.value = _section_node(candidate.value)
            groups.setdefault(int(match[2] or 1), {}).setdefault(match[1], []).append(candidate)

    seen = {}
    dropped = set()
    for number, sides in sorted(groups.items()):
        values = [{c.value for c in sides.get(side, [])} for side in ('from', 'to')]
        if any(len(items) != 1 for items in values):
            continue
        pair = tuple(next(iter(items)) for items in values)
        target = seen.setdefault(pair, number)
        evidence = russian_sources.get(pair) or _russian_section_evidence(
            [item for group in sides.values() for c in group for item in c.evidence], pair)
        if evidence:
            russian_sources[pair] = evidence
        for side, key, target_key, value in zip(('from', 'to'), _section_keys(number), _section_keys(target), pair):
            group = sides[side]
            destination = groups[target][side][0]
            if key in project.header and _section_node(project.header[key]) == value:
                project.header.setdefault(target_key, value)
                if _section_node(project.header[target_key]) == value:
                    project.header[target_key] = value
                    destination.selected = True
                    destination.needs_review = False
                    project.header_originals[target_key] = value
                    if key != target_key:
                        project.header.pop(key)
                        project.header_originals.pop(key, None)
            if any(c.selected for c in group) and project.header.get(target_key) == value:
                destination.selected = True
            dropped.update(id(c) for c in group if c is not destination)
    for pair, number in seen.items():
        if pair in russian_sources:
            for side in ('from', 'to'):
                groups[number][side][0].evidence = list(russian_sources[pair])
    if dropped:
        project.candidates = [c for c in project.candidates if id(c) not in dropped]


def _prepare_section_endpoints(project):
    legacy = [candidate for candidate in project.candidates if _is_legacy_section(candidate.field)]
    old_values = {key: value for key, value in project.header.items() if _is_legacy_section(key)}
    pairs = {}
    russian_sources = {}
    for candidate in legacy:
        pair = _section_pair(candidate.value)
        if not pair:
            continue
        evidence = _russian_section_evidence(candidate.evidence, pair)
        russian = bool(evidence)
        if russian:
            russian_sources.setdefault(pair, evidence)
        current = pairs.get(pair)
        if current is None or (russian and not current[1]):
            pairs[pair] = candidate, russian

    accepted = {pair for value in old_values.values() if (pair := _section_pair(value))}
    for pair in sorted(accepted):
        pairs.setdefault(pair, (Candidate(), False))

    _merge_split_sections(project, russian_sources)
    kept = [candidate for candidate in project.candidates if not _is_legacy_section(candidate.field)]
    existing = {}
    for candidate in kept:
        match = re.fullmatch(r'section_(from|to)(?:__(\d+))?', candidate.field)
        if match:
            existing.setdefault(int(match[2] or 1), {})[match[1]] = _section_node(candidate.value)
    known = {(values.get('from'), values.get('to')): number for number, values in existing.items()}
    for pair, (candidate, russian) in pairs.items():
        number = known.get(pair)
        if number is None:
            number = max(existing, default=0) + 1
            existing[number] = dict(zip(('from', 'to'), pair))
            for key, value in zip(_section_keys(number), pair):
                kept.append(replace(candidate, field=key, value=value, original_value=value,
                                    selected=pair in accepted,
                                    needs_review=pair not in accepted and candidate.needs_review))
        if pair in accepted:
            for key, value in zip(_section_keys(number), pair):
                project.header.setdefault(key, value)
                project.header_originals.setdefault(key, value)

    for key in old_values:
        project.header.pop(key, None)
        project.header_originals.pop(key, None)
    project.candidates = kept
    _merge_split_sections(project, russian_sources)


_nv_old_layout = header_layout
def header_layout(project):
    _prepare_section_endpoints(project)
    result = _nv_old_layout(project)
    position = next((i for i, (key, _) in enumerate(result) if key == 'section'), len(result))
    fields = {key for key, value in project.header.items() if value} | {c.field for c in project.candidates}
    pattern = re.compile(r'section_(?:coordinate_)?(?:from|to)(?:__(\d+))?')
    numbers = {1} | {int(m[1] or 1) for key in fields if (m := pattern.fullmatch(key))}
    before = [(key, label) for key, label in result[:position] if not pattern.fullmatch(key)]
    after = [(key, label) for key, label in result[position:]
             if not _is_legacy_section(key) and not pattern.fullmatch(key)]
    def has_material_coordinates(key):
        from .material_fields import field_key
        parts = split_field(key)
        if not parts or parts[0] not in {'coordinates_from', 'coordinates_to'}:
            return True
        return any(field_key(base, parts[1], parts[2]) in fields
                   for base in ('coordinates_from', 'coordinates_to'))

    after = [(key, label) for key, label in after if has_material_coordinates(key)]
    endpoints = []
    for number in sorted(numbers):
        suffix = f' {number}' if number > 1 else ''
        endpoints.extend(zip(_section_keys(number), ('Участок от' + suffix, 'Участок до' + suffix)))
        key_suffix = f'__{number}' if number > 1 else ''
        coordinate_keys = tuple('section_coordinate_' + direction + key_suffix for direction in ('from', 'to'))
        if not fields.intersection((*_section_keys(number), *coordinate_keys)):
            continue
        for direction, label in (('from', 'Координаты от'), ('to', 'Координаты до')):
            key = 'section_coordinate_' + direction + key_suffix
            endpoints.append((key, label + suffix))
    if any(key.startswith('section_coordinate_') for key, _ in endpoints):
        after = [(key, label) for key, label in after
                 if key not in {'work_coordinates_from', 'work_coordinates_to'} or key in fields]
    return before + endpoints + after
