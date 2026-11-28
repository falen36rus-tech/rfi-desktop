"""Recognize named section endpoints on drawings and check their Excel spelling."""

from .scheme_coordinates import is_retired_coordinate

_SECTION_ENDPOINT = re.compile(r'section_(?:from|to)(?:__\d+)?')
_SECTION_DRAWING_TITLE = re.compile(
    r'монтажн\w*\s+схем|исполнительн\w*[\s-]+геодезическ\w*\s+схем'
    r'|(?:installation|erection)\s+(?:diagram|drawing|scheme)|as[- ]built\s+(?:survey|geodetic)',
    re.I,
)
_VERIFIED_DRAWING_SECTION = 'Участок со схемы, написание и направление сверены со справочником 1С.'
_REGISTERED_SECTIONS = 'ВсеУчасткиТрубопроводовNVK1C.xlsx'
_RD_BASE = re.compile(r'\bGCC(?:-[A-Z0-9]+){5}\b', re.I)


def _registered_sections_path():
    config = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'RFI Desktop' / 'nvk_settings.json'
    try:
        selected = json.loads(config.read_text(encoding='utf-8')).get('sections_1c')
        if selected and Path(selected).is_file():
            return Path(selected)
    except (OSError, ValueError, AttributeError):
        pass
    from . import __version__

    directory = (Path(sys.executable).parent if getattr(sys, 'frozen', False)
                 else Path.cwd() / ('release_' + __version__.replace('.', '')) / 'RFI_Desktop')
    shared = directory.parent.parent / 'reference' / _REGISTERED_SECTIONS
    return shared if shared.is_file() else directory / 'reference' / _REGISTERED_SECTIONS


@lru_cache(maxsize=2)
def _registered_section_pairs(path, size, modified):
    rows = iter(_nv_rows(path))
    header = next(rows, {})
    if tuple(header.get(column) for column in 'ACDE') != (
        'МастерДокумент', 'НаименованиеСети', 'УчастокОт', 'УчастокДо',
    ):
        raise ValueError('В выгрузке 1С отсутствуют столбцы участков.')
    pairs = defaultdict(set)
    for row in rows:
        code = _RD_BASE.search(row.get('A', ''))
        network = re.search(r'\(([^()]+)\)\s*$', row.get('C', ''))
        pair = tuple(row.get(column, '').strip() for column in 'DE')
        if code and network and all(value and value != '-' for value in pair):
            pairs[code[0].upper(), network[1].strip().upper()].add(pair)
    return pairs


def _section_registry(candidates):
    codes = {match[0].upper() for candidate in candidates
             if candidate.field.split('__', 1)[0] == 'rd_code'
             for match in _RD_BASE.finditer(candidate.value)}
    networks = {candidate.value.strip().upper() for candidate in candidates
                if candidate.field == 'network' and candidate.value.strip()}
    try:
        path = _registered_sections_path()
        stat = path.stat()
        registry = _registered_section_pairs(path, stat.st_size, stat.st_mtime_ns)
    except (OSError, ValueError, KeyError, _nv_zip.BadZipFile, _nv_xml.ParseError):
        return set(), False
    pairs = {pair for (code, network), values in registry.items()
             if (not codes or code in codes) and (not networks or network in networks)
             for pair in values}
    return pairs, len(codes) == len(networks) == 1


def _section_line_evidence(page):
    return _line_groups(page.evidence, angle=(page.rotation + page.ocr_rotation) % 360,
                        width=page.width, height=page.height)


def _section_key(value):
    key = _section_label_key(value)[0]
    # UP is the Latin transliteration of УП, in addition to mixed-script OCR.
    key = re.sub(r'(?<![A-ZА-ЯЁ])[UУY][PРП](?=\d)', 'УП', key)
    return key.translate(_SECTION_HOMOGLYPHS)


def _section_prefix_matches(reading, registered):
    prefix = _section_label_key(reading)[1]
    return not prefix or prefix == _section_label_key(registered)[1]


def _drawing_section_pairs(pages, registered_pairs, scoped):
    by_key = defaultdict(set)
    for pair in registered_pairs:
        key = tuple(map(_section_key, pair))
        by_key[key].add((pair, False))
        if key[::-1] != key or pair[::-1] != pair:
            by_key[key[::-1]].add((pair, True))

    def register(raw):
        matches = {(pair, reversed_reading)
                   for pair, reversed_reading in by_key[tuple(map(_section_key, raw))]
                   if all(_section_prefix_matches(value, label)
                          for value, label in zip(raw, pair[::-1] if reversed_reading else pair))}
        if len({pair for pair, _ in matches}) == 1:
            return min(matches, key=lambda match: match[1])
        return None

    found = {}
    for page in pages:
        if page.method in {'skipped', 'error'}:
            continue
        named_drawing = bool(_SECTION_DRAWING_TITLE.search(' '.join(page.text.split())))
        if page.kind != 'diagram' and not (page.kind == 'unknown' and named_drawing):
            continue
        found_on_page = False
        for line in _section_line_evidence(page):
            text = _section_text(' '.join(item.text for item in line))
            matches = [_section_nodes(match) for match in _section_phrase.finditer(text)]
            if not matches and (pair := _section_pair(text)):
                if tuple(map(_section_key, pair)) in by_key:
                    matches.append(pair)
            for raw in matches:
                match = register(raw)
                if match is None:
                    continue
                pair, _ = match
                source = (line, line)
                score = (True, named_drawing, True)
                if pair not in found or score > found[pair][0]:
                    found[pair] = (score, source)
                found_on_page = True

        if found_on_page or not scoped:
            continue
        labels = defaultdict(list)
        for item in page.evidence:
            if item.bbox and item.text.strip():
                labels[_section_key(item.text)].append(item)
        possible = {}
        for pair in sorted(registered_pairs):
            sides = [[item for item in labels.get(_section_key(label), ())
                      if _section_prefix_matches(item.text, label)]
                     for label in pair]
            if all(len(side) == 1 for side in sides) and sides[0] != sides[1]:
                possible[pair] = tuple(sides)
        # A drawing may contain several unrelated nodes. Only infer a range if
        # both visible labels belong to a single registered pair on that page.
        counts = defaultdict(int)
        for pair in possible:
            for key in map(_section_key, pair):
                counts[key] += 1
        for pair, source in possible.items():
            if all(counts[_section_key(label)] == 1 for label in pair):
                score = (True, named_drawing, False)
                if pair not in found or score > found[pair][0]:
                    found[pair] = (score, source)
    return found


def complete_supplied_sections(candidates, pages):
    # The old extraction and card lookup call this hook before the RFI/RD
    # fields are available. The final extraction below has the full context.
    return None


_extract_before_drawing_sections = extract_document


def extract_document(*args, progress=None, **kwargs):
    def report(done, total, message):
        if message == 'Сверяются координаты и обозначения материалов на схемах':
            return
        progress(done, total, message)

    result = _extract_before_drawing_sections(*args, progress=report if progress else None, **kwargs)
    result.candidates[:] = [c for c in result.candidates if not is_retired_coordinate(c.field)]
    if result.cancelled or _extraction_profile(result.document) == CIVIL:
        return result

    candidates = result.candidates
    registry, scoped = _section_registry(candidates)
    sections = _drawing_section_pairs(result.document.pages, registry, scoped)
    candidates[:] = [c for c in candidates if c.field != 'section' and not _SECTION_ENDPOINT.fullmatch(c.field)]
    for slot, (pair, (_, sources)) in enumerate(sections.items(), 1):
        suffix = f'__{slot}' if slot > 1 else ''
        for field, value, evidence in zip(('section_from', 'section_to'), pair, sources):
            candidates.append(Candidate(field + suffix, value, list(evidence), needs_review=True, reason=_VERIFIED_DRAWING_SECTION))
    return result
