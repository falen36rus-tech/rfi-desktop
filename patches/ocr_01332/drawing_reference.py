"""Use ordered drawing labels when the section reference has no coordinate match."""

from difflib import SequenceMatcher
from .coordinate_format import coordinate_field as _is_coordinate_field
from .spatial_materials import callout_nodes, reading_items

_DRAWING_ENDPOINT = re.compile(
    r'(?:section_coordinate_|work_coordinates_|coordinates_)(from|to)(?:__(\d+))?'
)
_SECTION_HOMOGLYPHS = str.maketrans('АВЕКМНОРСТХ', 'ABEKMHOPCTX')


_section_reference_path_before_drawing = _section_reference_path


def _section_reference_path():
    path = _section_reference_path_before_drawing()
    if path.is_file() or getattr(sys, 'frozen', False):
        return path
    from . import __version__
    release = 'release_' + __version__.replace('.', '')
    return Path.cwd() / release / 'RFI_Desktop' / 'reference' / _SECTION_REFERENCE_FILE


@lru_cache(maxsize=2)
def _section_reference_search(path, size, modified):
    index = _index_section_reference(path, size, modified)
    _, by_pair_points = _index_section_aliases(path, size, modified)
    points_by_network = defaultdict(set)
    names_by_network = defaultdict(set)
    for pair, rows in index.items():
        for network, points, *_ in rows:
            points_by_network[network].update(point for point in points if point)
            names_by_network[network].update(pair)
    return by_pair_points, points_by_network, names_by_network


def _load_section_reference_search():
    try:
        path = _section_reference_path()
        stat = path.stat()
        return _section_reference_search(path, stat.st_size, stat.st_mtime_ns)
    except (OSError, ValueError, _nv_zip.BadZipFile, _nv_xml.ParseError):
        return None


def _reference_points_for_network(points_by_network, networks):
    if len(networks) == 1:
        return points_by_network.get(next(iter(networks)), ())
    groups = (points_by_network.get(code, ()) for code in networks) if networks else points_by_network.values()
    return set().union(*groups)


def _coordinate_with_reference(value, known_points):
    text = _reference_format_coordinate(value)
    if known_points is not None and _reference_valid_point(text) and _catalog_point(text) not in known_points:
        text = re.sub(r'^(\d+)A(?=\+)', r'\1А', text)
    return text


def _correct_drawing_label(text, names):
    code, prefix = _section_label_key(text)
    if not code:
        return None
    numeric = re.findall(r'\d+', code)
    similar = []
    for name, other, other_prefix in names.get(tuple(numeric), ()):
        if prefix and prefix != other_prefix:
            continue
        display = name if prefix else _SECTION_PREFIX.sub('', name)
        if other == code:
            similar.append((1.0 if _section_node(text) == display else .99, display))
        elif numeric and numeric == re.findall(r'\d+', other):
            if code.translate(_SECTION_HOMOGLYPHS) == other.translate(_SECTION_HOMOGLYPHS):
                similar.append((.98, display))
            elif min(len(code), len(other)) >= 6:
                score = SequenceMatcher(None, code, other, autojunk=False).ratio()
                if score >= .84:
                    similar.append((score, display))
    if not similar:
        return None
    best = max(score for score, _ in similar)
    alternatives = {name for score, name in similar if score == best or (best < .98 and best - score < .06)}
    return next(iter(alternatives)) if len(alternatives) == 1 else None


def _drawing_reference_labels(pages, names):
    by_point = defaultdict(dict)
    ordered = {}
    corrected = {}
    name_groups = defaultdict(list)
    for name in names:
        key, prefix = _section_label_key(name)
        name_groups[tuple(re.findall(r'\d+', key))].append((name, key, prefix))

    def correct(text):
        if text not in corrected:
            corrected[text] = _correct_drawing_label(text, name_groups)
        return corrected[text]

    for page in pages:
        if page.kind != 'diagram' or page.method == 'skipped':
            continue
        for group in _line_groups(page.evidence, angle=(page.rotation + page.ocr_rotation) % 360,
                                  width=page.width, height=page.height):
            text = _section_text(' '.join(item.text for item in group))
            for match in _section_phrase.finditer(text):
                pair = tuple(correct(match[key]) for key in ('start', 'end'))
                if all(pair):
                    ordered.setdefault(pair, list(group))
        items = reading_items(page)
        for node in callout_nodes(page):
            point = _catalog_point(node.value)
            if not point:
                continue
            for item in items:
                gap = node.box[1] - item.box[3]
                if not -2 <= gap <= 24 or min(item.box[2], node.box[2]) <= max(item.box[0], node.box[0]):
                    continue
                if name := correct(item.text):
                    by_point[point].setdefault(name, [item.evidence, *node.evidence])
    return by_point, ordered


def _fill_reference_sections(candidates, pages, reference):
    by_pair_points, _, names_by_network = reference
    networks = {c.value for c in candidates if c.field == 'network' and c.value}
    if len(networks) > 1:
        return

    slots = defaultdict(lambda: defaultdict(list))
    for candidate in candidates:
        if match := _DRAWING_ENDPOINT.fullmatch(candidate.field):
            suffix = f'__{match[2]}' if match[2] and match[2] != '1' else ''
            slots[suffix][match[1]].append(candidate)

    names = names_by_network.get(next(iter(networks)), ()) if networks else ()
    drawing = None
    for suffix, coordinates in (slots or {'': {}}).items():
        fields = tuple('section_' + direction + suffix for direction in ('from', 'to'))
        existing = [[c for c in candidates if c.field == field and c.value] for field in fields]
        confirmed = [[c for c in options if c.selected or c.reason.startswith('Обозначение со схемы сверено')
                      or _section_node(c.value) in names] for options in existing]
        if all(confirmed):
            continue

        endpoints = []
        for direction in ('from', 'to'):
            options = coordinates.get(direction, [])
            scoped = [c for c in options if c.field.startswith('section_coordinate_')]
            readings = {point for c in (scoped or options) if (point := _catalog_point(c.value))}
            endpoints.append(next(iter(readings)) if len(readings) == 1 else None)
        pairs = {pair for pair, row in by_pair_points.get(tuple(endpoints), ())
                 if (not networks or row[0] in networks)
                 and all(not options or any(_section_labels_agree(c.value, label) for c in options)
                         for options, label in zip(existing, pair))}
        if len(pairs) == 1:
            pair = next(iter(pairs))
            for field, options, label in zip(fields, existing, pair):
                if not options:
                    candidates.append(Candidate(field, _SECTION_PREFIX.sub('', label), needs_review=True,
                                                reason=f'{_OD_SECTION_SOURCE}, совпали обе координаты и направление.'))
            continue
        if len(networks) != 1:
            continue
        if drawing is None:
            drawing = _drawing_reference_labels(pages, names)
        by_point, ordered = drawing
        explicit = {pair: evidence for pair, evidence in ordered.items()
                    if all(not options or any(_section_labels_agree(c.value, label) for c in options)
                           for options, label in zip(confirmed, pair))}
        for side, (field, options, point) in enumerate(zip(fields, confirmed, endpoints)):
            if options:
                continue
            matches = by_point.get(point, {})
            if not matches and len(slots) <= 1 and len(explicit) == 1:
                pair, evidence = next(iter(explicit.items()))
                matches = {pair[side]: evidence}
            if len(matches) == 1:
                name, evidence = next(iter(matches.items()))
                if not any(c.value == name for c in existing[side]):
                    candidates.append(Candidate(field, name, list(evidence), needs_review=True,
                                                reason='Обозначение со схемы сверено со справочником по сети. Проверьте координаты.'))


_complete_before_drawing_reference = complete_supplied_sections


def complete_supplied_sections(candidates, pages):
    _complete_before_drawing_reference(candidates, pages)
    reference = _load_section_reference_search()
    if reference is None:
        return
    _fill_reference_sections(candidates, pages, reference)
    networks = {c.value for c in candidates if c.field == 'network' and c.value}
    known = _reference_points_for_network(reference[1], networks)
    for candidate in candidates:
        if _is_coordinate_field(candidate.field):
            candidate.value = _coordinate_with_reference(candidate.value, known)


