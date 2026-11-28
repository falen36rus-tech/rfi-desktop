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


def _section_registry(candidates, pages=()):
    codes = {match[0].upper() for candidate in candidates
             if candidate.field.split('__', 1)[0] == 'rd_code'
             for match in _RD_BASE.finditer(candidate.value)}
    networks = {candidate.value.strip().upper() for candidate in candidates
                if candidate.field == 'network' and candidate.value.strip()}
    hints = [_profile_page_context(page) for page in pages]
    codes = codes or {code for sheet_codes, _ in hints for code in sheet_codes}
    networks = networks or {network for _, sheet_networks in hints for network in sheet_networks}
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
    key = re.sub(r'(^|AR)[UУY][PРП](?=[\dЗ])', r'\1УП', key)
    key = re.sub(r'(?<=УП)З$', '3', key)
    return key.translate(_SECTION_HOMOGLYPHS)


def _section_prefix_matches(reading, registered):
    prefix = _section_label_key(reading)[1]
    return not prefix or _section_label_key(registered)[1] in ('', prefix)


_PROFILE_TITLE = re.compile(r'продольн\w*\s+профил\w*', re.I)
_PROFILE_FOOTNOTE = re.compile(
    r'между\s+колод\w*\s+([\w/–—-]+)\s+[иu]\s*([\w/–—-]+?)(?=\s*у[ч4][ао]сток|\s|$)', re.I,
)
_LEGEND_CODE_LINE = re.compile(r'^\s*([A-ZА-ЯЁ])\s*[-—–:=]\s*(.+)', re.I)
_LEGEND_TITLE = re.compile(r'условн\w*\s+обозн\w*', re.I)
_PROFILE_NODE_ROW = re.compile(r'номер\s+колод\w*.*точк', re.I)
_PRESENTED_TITLE = re.compile(r'^\s*к\s*пред[ъь]?я[вд]л\w*', re.I)
_VOLUME_LINE = re.compile(
    r'^\s*(?:(?:длин[аоы]|объ[её]м|количество|площадь)\s+)?'
    r'(?P<material>[А-ЯЁA-Z][^—–:=]*?)\s*[-—–:=]\s*'
    r'(?P<amount>\d+(?:[.,]\d+)?)\s*(?P<unit>м\s*п\.?|м[23²³]?|шт\.?|т\b|кг\b|m[23²³]?)'
    r'(?![\w%])', re.I,
)
_LEGEND_MATERIAL = re.compile(
    r'^\s*(?:[A-ZА-ЯЁ]\s*)?[-—–]?\s*(труб[ао]|футляр)\s*'
    r'(?:[ØøФф∅⌀0ОΦ9]\s*)?(\d{2,4})\s*[xх×]\s*(\d+(?:[.,]\d+)?)\b', re.I,
)
_RFI_VOLUME_FIELD = 'rfi_volume'
_RFI_VOLUME_LABEL = 'Объёмы по RFI'


def _profile_items(page):
    from .form_parser import _items, _without_overlay_duplicates
    return _without_overlay_duplicates(_items(page))


def _profile_page_context(page):
    texts = [item.text for item in page.evidence]
    title = next((text for text in texts if _PROFILE_TITLE.search(text)), '')
    if not title and not any(_PROFILE_NODE_ROW.search(text) for text in texts):
        return set(), set()
    code = {m[0].upper() for text in texts
            for m in re.finditer(r'\bGCC(?:-[A-Z0-9]+){5}(?=-NVK\b)', text, re.I)}
    network = set(re.findall(r'\b(?:FW|OD|PW|WS|SS)\b', title.upper()))
    if not network:
        network = {match[1].upper() for text in texts
                   for match in re.finditer(r'сет[ьи]\s+(FW|OD|PW|WS|SS)\b', text, re.I)}
    return code, network


def _profile_node_items(page):
    items = _profile_items(page)
    labels = [item for item in items if _PROFILE_NODE_ROW.search(item.text)]
    if len(labels) != 1:
        return []
    _, top, right, bottom = labels[0].box
    center = (top + bottom) / 2
    return sorted((item for item in items if item.box[0] > right and
                   item.box[1] - 9 <= center <= item.box[3] + 9 and
                   item.box[3] - item.box[1] > item.box[2] - item.box[0]),
                  key=lambda item: item.box[0])


def _profile_node_columns(page):
    columns = []
    for item in _profile_node_items(page):
        if columns and abs(item.box[0] - columns[-1][0].box[0]) < 8:
            columns[-1].append(item)
        else:
            columns.append([item])
    return columns


def _profile_endpoints(page, pairs):
    columns = [column for column in _profile_node_columns(page)
               if any(re.search(r'\d', item.text) for item in column)]
    if len(columns) < 2:
        return []

    def match_columns(left, right):
        matches = {}
        for pair in pairs:
            for oriented in ((left, right), (right, left)):
                reads = [[item for item in items if _section_key(item.text) == _section_key(label)
                          and _section_prefix_matches(item.text, label)]
                         for items, label in zip(oriented, pair)]
                if all(reads):
                    matches.setdefault(pair, tuple([side[0].evidence] for side in reads))
        return list(matches.items())

    outer = match_columns(columns[0], columns[-1])
    if outer:
        return outer if len(outer) == 1 else []
    if len(columns) < 3:
        return []
    connected = [match_columns(left, right) for left, right in zip(columns, columns[1:])]
    if not all(len(link) == 1 for link in connected):
        return []
    sections = [link[0] for link in connected]
    # Interior nodes from the profile can split one displayed span into
    # several registered sections. Keep the workbook direction for each.
    if len({pair for pair, _ in sections}) != len(sections):
        return []
    return sections


def _reread_profile_columns(document, pairs, engine, cancel_event):
    if not pairs or not engine.available:
        return
    import fitz
    import io
    from PIL import Image

    keys = {_section_key(label) for pair in pairs for label in pair}
    with fitz.open(document.path) as pdf:
        for page in document.pages:
            if _cancelled(cancel_event):
                return
            if page.kind != 'diagram' or page.method == 'skipped' or _profile_endpoints(page, pairs):
                continue
            columns = [column for column in _profile_node_columns(page)
                       if any(re.search(r'\d', item.text) for item in column)]
            if len(columns) < 2:
                continue
            angle = (page.rotation + page.ocr_rotation) % 360
            width, height = (page.height, page.width) if angle in (90, 270) else (page.width, page.height)
            for column in (columns[0], columns[-1]):
                if any(_section_key(item.text) in keys for item in column):
                    continue
                bounds = (min(i.box[0] for i in column) - 3, min(i.box[1] for i in column) - 18,
                          max(i.box[2] for i in column) + 4, max(i.box[3] for i in column) + 2)
                clip = fitz.Rect(_reading_bbox(bounds, (-angle) % 360, width, height))
                source = pdf[page.number - 1]
                clip &= source.rect
                if clip.is_empty or max(clip.width, clip.height) > 175:
                    continue
                pix = source.get_pixmap(matrix=fitz.Matrix(4, 4), clip=clip, alpha=False)
                with Image.open(io.BytesIO(pix.tobytes('png'))) as image:
                    rotated = image.rotate((angle - 90) % 360, expand=True)
                    buffer = io.BytesIO()
                    rotated.save(buffer, format='PNG')
                result = engine.recognize(buffer.getvalue(), cancel_event=cancel_event)
                readings = {word.text for word in result.words if _section_key(word.text) in keys}
                if len(readings) == 1:
                    page.evidence.append(Evidence(document.id, page.number, tuple(clip),
                                                  next(iter(readings)), 'ocr-profile-label'))


def _presented_materials(page):
    items = _profile_items(page)
    headings = [item for item in items if _PRESENTED_TITLE.match(item.text)]
    if not headings:
        return None
    legend = defaultdict(dict)
    legend_titles = [item for item in items if _LEGEND_TITLE.search(item.text)]
    for item in items:
        if legend_titles and not any(
                title.box[0] - 12 <= item.box[0] <= title.box[2] + 42 and
                title.box[1] <= item.box[1] <= title.box[3] + 155 for title in legend_titles):
            continue
        if match := _LEGEND_MATERIAL.match(item.text):
            kind = 'Футляр' if match[1].lower().startswith('футляр') else 'Труба'
            label = f'{kind} Ø{match[2]}×{match[3].replace(".", ",")}'
            legend[kind].setdefault(label, item.evidence)
        else:
            label = None
        if code := _LEGEND_CODE_LINE.match(item.text):
            legend[_section_key(code[1])].setdefault(label or code[2].strip(), item.evidence)
    found = {}
    for title in headings:
        left, top, _, bottom = title.box
        height = max(bottom - top, 5)
        for item in sorted(items, key=lambda item: item.box[1]):
            if not (top - height / 3 <= item.box[1] <= bottom + 8 * height and
                    abs(item.box[0] - left) <= 3 * height):
                continue
            text = _PRESENTED_TITLE.sub('', item.text) if item is title else item.text
            match = _VOLUME_LINE.match(text)
            if not match:
                continue
            material = match['material'].strip()
            hints = {'трубы': 'Труба', 'труба': 'Труба', 'футляра': 'Футляр', 'футляр': 'Футляр'}
            material = hints.get(material.casefold(), material[0].upper() + material[1:])
            sources = [item.evidence]
            descriptors = _section_key(material) if len(material) == 1 else material
            descriptions = legend[descriptors]
            if len(material) == 1 and len(descriptions) != 1:
                continue
            if len(descriptions) == 1:
                material, evidence = next(iter(descriptions.items()))
                sources.append(evidence)
            unit = match['unit'].lower().replace('m', 'м').replace(' ', '').rstrip('.')
            unit = {'мп': 'м', 'м2': 'м²', 'м3': 'м³'}.get(unit, unit)
            line = f'{material} — {match["amount"].replace(".", ",")} {unit}'
            found.setdefault(line, sources)
    if found:
        return '; '.join(found), [e for sources in found.values() for e in sources]
    return None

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
        profile = bool(_PROFILE_TITLE.search(page.text) or _PROFILE_NODE_ROW.search(page.text))
        named_drawing = profile or bool(_SECTION_DRAWING_TITLE.search(' '.join(page.text.split())))
        if page.kind != 'diagram' and not (page.kind == 'unknown' and named_drawing):
            continue
        if profile and (endpoints := _profile_endpoints(page, registered_pairs)):
            for pair, source in endpoints:
                found.setdefault(pair, ((True, True, True), source))
            continue
        found_on_page = False
        for line in _section_line_evidence(page):
            text = _section_text(' '.join(item.text for item in line))
            matches = [_section_nodes(match) for match in _section_phrase.finditer(text)]
            if not matches and (pair := _section_pair(text)):
                if tuple(map(_section_key, pair)) in by_key:
                    matches.append(pair)
            if profile:
                matches.extend(match.groups() for match in _PROFILE_FOOTNOTE.finditer(text))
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


def _retry_inverted_profile(document, engine, cancel_event, progress):
    from dataclasses import replace
    pages = [page for page in document.pages if page.kind == 'diagram' and page.method == 'ocr'
             and not (_PROFILE_TITLE.search(page.text) or _PROFILE_NODE_ROW.search(page.text))
             and re.search(r'NVK-DWG', page.text, re.I)
             and re.search(r'длин\w*|отклонени\w*\s+в\s+плане', page.text, re.I)]
    if not pages or not engine.available:
        return
    import fitz
    with fitz.open(document.path) as pdf:
        for page in pages:
            if _cancelled(cancel_event):
                return
            source = pdf[page.number - 1]
            matrix = source.rotation_matrix
            source.set_rotation(0)
            angle = (page.ocr_rotation + 180) % 360
            evidence, _, _ = _ocr_page(source, engine, document.id, page.number, matrix,
                                       cancel_event, progress, page.number - 1, len(pdf),
                                       image_rotation=angle)
            text = _text_from_evidence(evidence, angle=(page.rotation + angle) % 360,
                                       width=page.width, height=page.height)
            if _PROFILE_NODE_ROW.search(text) and _PROFILE_TITLE.search(text):
                document.pages[document.pages.index(page)] = replace(
                    page, text=text, evidence=evidence, ocr_rotation=angle)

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

    document = result.document
    from .ocr import LocalOCREngine
    engine = kwargs.get('ocr') or LocalOCREngine()
    cancel_event = kwargs.get('cancel_event')
    if any(page.kind == 'diagram' and page.method == 'ocr' for page in document.pages):
        _retry_inverted_profile(document, engine, cancel_event, progress)
    candidates = result.candidates
    registry, scoped = _section_registry(candidates, document.pages)
    if any(page.kind == 'diagram' and page.method == 'ocr' for page in document.pages):
        try:
            _reread_profile_columns(document, registry, engine, cancel_event)
        except OCRCancelled:
            result.cancelled = document.cancelled = True
            document.status = 'cancelled'
            return result
        except (OSError, ValueError, RuntimeError) as exc:
            document.warnings.append(f'Не удалось перечитать обозначения участков: {exc}')
    sections = _drawing_section_pairs(result.document.pages, registry, scoped)
    candidates[:] = [c for c in candidates if c.field != 'section' and not _SECTION_ENDPOINT.fullmatch(c.field)]
    by_page = defaultdict(set)
    pairs_by_slot = {}
    for slot, (pair, (_, sources)) in enumerate(sections.items(), 1):
        suffix = f'__{slot}' if slot > 1 else ''
        pairs_by_slot[suffix] = pair
        for field, value, evidence in zip(('section_from', 'section_to'), pair, sources):
            candidates.append(Candidate(field + suffix, value, list(evidence), needs_review=True,
                                        reason=_VERIFIED_DRAWING_SECTION, original_value=value))
        for item in (*sources[0], *sources[1]):
            by_page[item.page].add(suffix)
    volumes = [(page, entry) for page in result.document.pages
               if page.kind in {'diagram', 'unknown'} and page.method not in {'skipped', 'error'}
               and (entry := _presented_materials(page))]
    for page, (value, evidence) in volumes:
        slots = by_page[page.number]
        if not sections and len(volumes) == 1:
            slots = {''}
        if len(slots) > 1:
            # A single total on a sheet covering multiple registered ranges.
            # Keep it in one cell with its scope and never repeat or split it.
            ordered = sorted(slots, key=lambda slot: int(slot[2:]) if slot else 1)
            span = ', '.join(' → '.join(pairs_by_slot[slot]) for slot in ordered)
            value = f'Итого по участкам {span}: {value}'
            slots = {ordered[0]}
        if len(slots) == 1:
            suffix = next(iter(slots))
            candidates.append(Candidate(_RFI_VOLUME_FIELD + suffix, value, evidence, needs_review=True,
                                        reason='Материалы и объёмы из блока «К предъявлению» на схеме.'))
    return result
