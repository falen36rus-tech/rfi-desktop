"""Resolve OCR alternatives using the network and ordered reference coordinates."""

_SECTION_SLOT_FIELD = re.compile(r'(section_(?:coordinate_)?(?:from|to))(__\d+)?')
_SECTION_LABEL_FIELDS = ('section_from', 'section_to')
_SECTION_POINT_FIELDS = ('section_coordinate_from', 'section_coordinate_to')
_SECTION_PREFIX = re.compile(r'^(?:\d+-)+')


def _section_reference_path():
    config = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'RFI Desktop' / 'nvk_settings.json'
    try:
        configured = json.loads(config.read_text(encoding='utf-8')).get('sections')
        if configured and Path(configured).is_file():
            return Path(configured)
    except (OSError, ValueError, AttributeError):
        pass

    if getattr(sys, 'frozen', False):
        folder = Path(sys.executable).parent
        root = folder.parent.parent
    else:
        root = Path.cwd()
        folder = root / 'release_01330' / 'RFI_Desktop'
    shared = root / 'reference' / _SECTION_REFERENCE_FILE
    return shared if shared.is_file() else folder / 'reference' / _SECTION_REFERENCE_FILE


def _section_label_key(value):
    name = _section_node(value)
    prefix = _SECTION_PREFIX.match(name)
    short = name[prefix.end():] if prefix else name
    code = re.sub(r'[-/.\s]+', '', short)
    code = re.sub(r'^А(?=RУП\d+$)', 'A', code)
    return code, prefix[0] if prefix else ''


def _section_labels_agree(value, reference):
    code, prefix = _section_label_key(value)
    other_code, other_prefix = _section_label_key(reference)
    return code == other_code and (not prefix or prefix == other_prefix)


@lru_cache(maxsize=2)
def _index_section_aliases(path, size, modified):
    index = _index_section_reference(path, size, modified)
    by_labels = defaultdict(list)
    by_points = defaultdict(list)
    for pair, rows in index.items():
        key = tuple(_section_label_key(label)[0] for label in pair)
        for row in rows:
            by_labels[key].append((pair, row))
            if all(row[1]):
                by_points[row[1]].append((pair, row))
    return by_labels, by_points


def _slot_points(slot):
    return tuple({point for c in slot.get(field, ()) if (point := _catalog_point(c.value))}
                 for field in _SECTION_POINT_FIELDS)


def _verified_section_pairs(slots, by_points, networks):
    verified = {}
    for suffix, slot in slots.items():
        points = _slot_points(slot)
        if not all(len(side) == 1 for side in points):
            continue
        key = tuple(next(iter(side)) for side in points)
        labels = [slot.get(field, ()) for field in _SECTION_LABEL_FIELDS]
        observed = [[c for c in options if c.selected] or options for options in labels]
        pairs = {pair for pair, row in by_points.get(key, ())
                 if (not networks or row[0] in networks)
                 and all(any(_section_labels_agree(c.value, label) for c in options)
                         for options, label in zip(observed, pair))}
        if len(pairs) == 1:
            verified[suffix] = next(iter(pairs)), points
    return verified


def _resolve_section_alternatives(candidates, slots, by_points, networks):
    discarded = set()
    removed_slots = set()
    for suffix, (pair, points) in _verified_section_pairs(slots, by_points, networks).items():
        if suffix in removed_slots:
            continue
        slot = slots[suffix]
        for field, label in zip(_SECTION_LABEL_FIELDS, pair):
            options = slot[field]
            if any(c.selected for c in options):
                continue
            supported = [c for c in options if _section_labels_agree(c.value, label)]
            show_prefix = any(_section_label_key(c.value)[1] for c in supported)
            value = label if show_prefix else _SECTION_PREFIX.sub('', label)
            winner = next((c for c in supported if c.value == value), supported[0])
            if winner.value != value:
                winner.original_value = winner.original_value or winner.value
                winner.value = value
                winner.reason = 'Обозначение уточнено по справочнику участков 1С. Совпали обе координаты.'
            discarded.update(id(c) for c in options if c is not winner)
            slot[field] = [winner]

        for other_suffix, other in slots.items():
            if other_suffix == suffix or other_suffix in removed_slots:
                continue
            if any(c.selected for options in other.values() for c in options):
                continue
            if any(reading and reading != known for reading, known in zip(_slot_points(other), points)):
                continue
            if not all(other.get(field) and all(_section_labels_agree(c.value, label) for c in other[field])
                       for field, label in zip(_SECTION_LABEL_FIELDS, pair)):
                continue
            discarded.update(id(c) for options in other.values() for c in options)
            removed_slots.add(other_suffix)
    candidates[:] = [c for c in candidates if id(c) not in discarded]
    for suffix in removed_slots:
        slots.pop(suffix)


def _suggest_od_section_points(candidates):
    networks = {c.value for c in candidates if c.field == 'network' and c.value}
    if len(networks) > 1:
        return
    slots = defaultdict(lambda: defaultdict(list))
    for candidate in candidates:
        if match := _SECTION_SLOT_FIELD.fullmatch(candidate.field):
            slots[match[2] or ''][match[1]].append(candidate)
    if not slots:
        return
    try:
        path = _section_reference_path()
        stat = path.stat()
        by_labels, by_points = _index_section_aliases(path, stat.st_size, stat.st_mtime_ns)
    except (OSError, ValueError, _nv_zip.BadZipFile, _nv_xml.ParseError):
        return
    _resolve_section_alternatives(candidates, slots, by_points, networks)

    for suffix, slot in slots.items():
        labels = [slot.get(field, ()) for field in _SECTION_LABEL_FIELDS]
        keys = [{_section_label_key(c.value)[0] for c in options} for options in labels]
        if any(len(side) != 1 for side in keys):
            continue
        known = _slot_points(slot)
        if not networks and not any(known):
            continue
        key = tuple(next(iter(side)) for side in keys)
        matches = [(pair, row) for pair, row in by_labels.get(key, ())
                   if (not networks or row[0] in networks)
                   and all(all(_section_labels_agree(c.value, label) for c in options) for options, label in zip(labels, pair))
                   and all(not readings or readings == {row[1][side]} for side, readings in enumerate(known))]
        for side, field in enumerate(_SECTION_POINT_FIELDS):
            if known[side] or not matches or len({row[1][side] for _, row in matches}) != 1:
                continue
            pair, (_, points, values, columns, row) = matches[0]
            if points[side] is not None:
                reason = f'{_OD_SECTION_SOURCE}, {_SECTION_REFERENCE_SHEET}!{columns[side]}{row}. Совпала пара участков: {pair[0]} → {pair[1]}.'
                candidates.append(Candidate(field + suffix, values[side], needs_review=True, reason=reason))
