"""Recognize named section endpoints on drawings and check their Excel spelling."""

from decimal import Decimal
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
            points = tuple(_catalog_point(row.get(column, '')) for column in 'FG')
            pairs[code[0].upper(), network[1].strip().upper()].add((pair, points))
    return pairs


def _section_registry(candidates, pages=(), *, include_coordinates=False):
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
    rows = {row for (code, network), values in registry.items()
            if (not codes or code in codes) and (not networks or network in networks)
            for row in values}
    return (rows if include_coordinates else {pair for pair, _ in rows}), len(codes) == len(networks) == 1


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
_PRESENTED_TITLE = re.compile(r'^\s*(?:к\s*пред[ъь]?я[вд]л\w*|объ[ёе]мы\s+по\s+RFI|предъявляемые\s+объ[ёе]мы)\s*:?', re.I)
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


_DRAWING_COORDINATES = {
    'measured_from': 'Координаты со схемы от',
    'measured_to': 'Координаты со схемы до',
}
_AXIS_READING = re.compile(r'(\d{2})\s*([А-ЯЁA-Z56])\s*\+\s*(\d+[.,]\d+)', re.I)


def _read_drawing_point(text):
    normalized = []
    for match in _AXIS_READING.finditer(text.upper()):
        grid, axis, offset = match.groups()
        axis = axis.translate(str.maketrans({'5': 'Б', '6': 'Б', 'A': 'А', 'B': 'Б', 'В': 'Б'}))
        normalized.append(f'{grid}{axis}+{offset.replace(".", ",")}')
    if len(normalized) != 2:
        return None
    value = ' — '.join(normalized)
    point = _catalog_point(value)
    if point is None or point[0][1] == point[1][1]:
        return None
    return value, point


def _drawing_coordinate_pair(page):
    # The text accompanying the profile repeats the measured start/end
    # coordinates. A complete statement has four axes belonging to two points.
    statements = {}
    for item in _profile_items(page):
        text = item.text
        if not re.search(r'координат|coordinates?', text, re.I):
            continue
        axes = list(_AXIS_READING.finditer(text))
        if len(axes) != 4:
            continue
        pieces = [text[axes[i].start():axes[i+1].end()] for i in (0, 2)]
        readings = tuple(_read_drawing_point(piece) for piece in pieces)
        if all(readings):
            statements.setdefault(readings, item.evidence)
    return next(iter(statements.items())) if len(statements) == 1 else None


_FACTUAL_COORDINATE_ROW = re.compile(r'ф[ао]ктическ\w*\s+координ[ао]т\w*\s+оси', re.I)


def _profile_coordinate_pair(page):
    items = _profile_items(page)
    captions = [item for item in items if _FACTUAL_COORDINATE_ROW.search(item.text)]
    columns = _profile_node_columns(page)
    if len(captions) != 1:
        return None
    _, top, right, bottom = captions[0].box
    center = (top + bottom) / 2
    cells = [item for item in items if item.box[0] > right and
             any(char in item.text for char in '()') and
             item.box[1] - 4 <= center <= item.box[3] + 4 and len(_AXIS_READING.findall(item.text)) == 1]
    reread = [cell for cell in cells if cell.evidence.method == 'ocr-profile-axis']
    if len(reread) >= 4:
        cells = reread
    if len(cells) < 4:
        return None
    anchors = [columns[0][0].box[0], columns[-1][0].box[0]] if len(columns) >= 2 else [
        min(i.box[0] for i in cells), max(i.box[0] for i in cells)]
    points = []
    for anchor in anchors:
        nearby = [cell for cell in cells if abs(cell.box[0] - anchor) <= 65]
        alternatives = {}
        for left in nearby:
            for right_cell in nearby:
                gap = right_cell.box[0] - left.box[0]
                if not 4 <= gap <= 19:
                    continue
                point = _read_drawing_point(left.text + ' ' + right_cell.text)
                if point:
                    distance = abs((left.box[0] + right_cell.box[0]) / 2 - anchor)
                    if point not in alternatives or distance < alternatives[point][0]:
                        alternatives[point] = (distance, [left.evidence, right_cell.evidence])
        if not alternatives:
            return None
        ranked = sorted(alternatives, key=lambda reading: alternatives[reading][0])
        if len(ranked) > 1 and alternatives[ranked[1]][0] - alternatives[ranked[0]][0] < 4:
            return None
        points.append((ranked[0], alternatives[ranked[0]][1]))
    if points[0][0] == points[1][0]:
        return None
    return tuple(point for point, _ in points), [e for _, source in points for e in source]


def _reread_coordinate_strip(document, engine, cancel_event, progress):
    import fitz
    import io
    from PIL import Image

    if not engine.available:
        return
    with fitz.open(document.path) as pdf:
        for page in document.pages:
            if _cancelled(cancel_event):
                return
            if page.kind not in {'diagram', 'unknown'} or page.method not in {'ocr', 'pdf-text+ocr', 'partial'}:
                continue
            if _drawing_coordinate_pair(page):
                continue
            captions = [item for item in _profile_items(page) if _FACTUAL_COORDINATE_ROW.search(item.text)]
            if len(captions) != 1:
                continue
            _, top, right, bottom = captions[0].box
            angle = (page.rotation + page.ocr_rotation) % 360
            width, height = (page.height, page.width) if angle in (90, 270) else (page.width, page.height)
            columns = _profile_node_columns(page)
            end = columns[-1][0].box[2] + 42 if len(columns) >= 2 else width * .76
            bounds = (right + 5, top - 28, min(end, width), bottom + 11)
            source = pdf[page.number - 1]
            clip = fitz.Rect(_reading_bbox(bounds, (-angle) % 360, width, height)) & source.rect
            if clip.is_empty or max(clip.width, clip.height) > 850:
                continue
            if progress:
                progress(page.number, len(pdf), 'Читаются фактические координаты границ на схеме')
            scale = 4
            pix = source.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
            rotation = (angle - 90) % 360
            with Image.open(io.BytesIO(pix.tobytes('png'))) as image:
                rotated = image.rotate(rotation, expand=True)
                rotated_width, rotated_height = rotated.size
                buffer = io.BytesIO()
                rotated.save(buffer, format='PNG')
            result = engine.recognize(buffer.getvalue(), cancel_event=cancel_event)
            for word in result.words:
                if not _AXIS_READING.search(word.text):
                    continue
                local = _reading_bbox(word.bbox, (-rotation) % 360, rotated_width, rotated_height)
                box = tuple((value + (pix.x if i % 2 == 0 else pix.y)) / scale
                            for i, value in enumerate(local))
                page.evidence.append(Evidence(document.id, page.number, box, word.text, 'ocr-profile-axis'))


def _coordinate_match(measured, registered):
    if registered is None:
        return False
    return all(
        (grid, axis) == (ref_grid, ref_axis) and abs(offset - ref_offset) <= Decimal('0.50')
        for (grid, axis, offset), (ref_grid, ref_axis, ref_offset) in
        zip(sorted(measured), sorted(registered))
    )


def _reconcile_drawing_coordinates(pages, rows, sections):
    coordinates = {}
    for page in pages:
        found = _drawing_coordinate_pair(page)
        if found:
            readings, evidence = found
            found = readings, [evidence]
        else:
            found = _profile_coordinate_pair(page)
        if not found:
            continue
        readings, evidence = found
        matches = set()
        for pair, registered in rows:
            for reverse, read in enumerate((readings, readings[::-1])):
                if all(_coordinate_match(point, ref) for (_, point), ref in zip(read, registered)):
                    matches.add((pair, reverse))
        named = {pair for pair, (_, sources) in sections.items()
                 if any(item.page == page.number for side in sources for item in side)}
        if named:
            matches = {option for option in matches if option[0] in named}
        if len(matches) == 1:
            pair, reverse = next(iter(matches))
            coordinates.setdefault(pair, (readings[::-1] if reverse else readings, evidence, True))
            sections.setdefault(pair, ((True, True, True), (evidence, evidence)))
        elif len(named) == 1:
            # Show measurements even when the spreadsheet does not confirm
            # them. Keep the PDF order and leave the assignment for review.
            coordinates.setdefault(next(iter(named)), (readings, evidence, False))
        else:
            coordinates.setdefault((None, page.number), (readings, evidence, False))
    return coordinates


def _presented_materials(page):
    items = _profile_items(page)
    headings = [item for item in items if _PRESENTED_TITLE.match(item.text)]
    fallback = not headings
    if fallback and _PROFILE_TITLE.search(page.text):
        width = page.height if (page.rotation + page.ocr_rotation) % 180 else page.width
        headings = [item for item in items if item.box[0] > width * .66
                    and re.match(r'длин[аоы]\s+(?:трубы|футляра)\b', item.text, re.I)
                    and _VOLUME_LINE.match(item.text)]
    if not headings:
        return None
    legend = defaultdict(dict)
    markers = defaultdict(set)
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
            for symbol in items:
                if (re.fullmatch(r'[A-ZА-ЯЁ]', symbol.text.strip(), re.I)
                        and 0 <= item.box[0] - symbol.box[2] <= 55
                        and abs((item.box[1] + item.box[3]) - (symbol.box[1] + symbol.box[3])) <= 12):
                    code = _section_key(symbol.text.strip())
                    legend[code].setdefault(label, item.evidence)
                    markers[label].add(code)
        else:
            label = None
        if code := _LEGEND_CODE_LINE.match(item.text):
            marker, name = _section_key(code[1]), label or code[2].strip()
            legend[marker].setdefault(name, item.evidence)
            markers[name].add(marker)
    material_rows = [item for item in items if re.search(r'обозначени[ея]\s+труб', item.text, re.I)]
    found = {}
    totals = {}
    for title in headings:
        left, top, _, bottom = title.box
        height = max(bottom - top, 5)
        for item in ([title] if fallback else sorted(items, key=lambda item: item.box[1])):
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
                if len(material_rows) == 1:
                    _, row_top, row_right, row_bottom = material_rows[0].box
                    for symbol in items:
                        if (symbol.box[0] > row_right and
                                row_top - 9 <= (symbol.box[1] + symbol.box[3]) / 2 <= row_bottom + 9
                                and _section_key(symbol.text.strip()) in markers[material]):
                            sources.append(symbol.evidence)
            unit = match['unit'].lower().replace('m', 'м').replace(' ', '').rstrip('.')
            unit = {'мп': 'м', 'м2': 'м²', 'м3': 'м³'}.get(unit, unit)
            # OCR can emit the same entry more than once from overlapping
            # tiles. Count it once, but sum distinct printed entries.
            key = (material, unit, match['amount'], round(item.box[1] / 5))
            if key in found:
                continue
            found[key] = sources
            total_key = (material, unit)
            totals[total_key] = totals.get(total_key, Decimal(0)) + Decimal(match['amount'].replace(',', '.'))
    if found:
        lines = [f'{material} — {format(amount, "f").replace(".", ",")} {unit}'
                 for (material, unit), amount in totals.items()]
        return '; '.join(lines), [e for sources in found.values() for e in sources]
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
    if result.cancelled:
        return result
    if _extraction_profile(result.document) == CIVIL:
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
            _reread_coordinate_strip(document, engine, cancel_event, progress)
        except OCRCancelled:
            result.cancelled = document.cancelled = True
            document.status = 'cancelled'
            return result
        except (OSError, ValueError, RuntimeError) as exc:
            document.warnings.append(f'Не удалось перечитать обозначения участков: {exc}')
    pages = [page for page in document.pages if page.kind in {'diagram', 'unknown'}
             and page.method not in {'skipped', 'error'}]
    sections = _drawing_section_pairs(pages, registry, scoped)
    coordinate_rows, _ = _section_registry(candidates, pages, include_coordinates=True)
    coordinates = _reconcile_drawing_coordinates(pages, coordinate_rows, sections)
    profile_pages = {page.number for page in pages if _FACTUAL_COORDINATE_ROW.search(page.text)}
    coordinate_pages = {e.page for _, evidence, _ in coordinates.values() for e in evidence}
    for number in sorted(profile_pages - coordinate_pages):
        document.warnings.append(f'Лист {number}: обе координаты границ не прочитаны полностью; нужна сверка.')
    candidates[:] = [c for c in candidates if c.field != 'section' and not _SECTION_ENDPOINT.fullmatch(c.field)]
    by_page = defaultdict(set)
    pairs_by_slot = {}
    slots_by_pair = {}
    for slot, (pair, (_, sources)) in enumerate(sections.items(), 1):
        suffix = f'__{slot}' if slot > 1 else ''
        pairs_by_slot[suffix] = pair
        slots_by_pair[pair] = suffix
        for field, value, evidence in zip(('section_from', 'section_to'), pair, sources):
            candidates.append(Candidate(field + suffix, value, list(evidence), needs_review=True,
                                        reason=_VERIFIED_DRAWING_SECTION, original_value=value))
        for item in (*sources[0], *sources[1]):
            by_page[item.page].add(suffix)
    free_slot = len(sections) + 1
    unmatched_pages = {}
    for pair, (readings, evidence, matched) in coordinates.items():
        suffix = slots_by_pair.get(pair)
        if suffix is None:
            suffix = f'__{free_slot}' if free_slot > 1 else ''
            unmatched_pages[evidence[0].page] = suffix
            free_slot += 1
        reason = ('Координаты со схемы, порядок подтверждён справочником Excel.' if matched else
                  'Координаты со схемы в порядке PDF; сверка со справочником не подтвердила направление.')
        for field, (value, _) in zip(_DRAWING_COORDINATES, readings):
            candidates.append(Candidate(field + suffix, value, evidence, needs_review=not matched,
                                        reason=reason, selected=matched, original_value=value))
    volumes = [(page, entry) for page in result.document.pages
               if page.kind in {'diagram', 'unknown'} and page.method not in {'skipped', 'error'}
               and (entry := _presented_materials(page))]
    for page, (value, evidence) in volumes:
        slots = by_page[page.number]
        if not slots:
            if page.number not in unmatched_pages:
                unmatched_pages[page.number] = f'__{free_slot}' if free_slot > 1 else ''
                free_slot += 1
            slots = {unmatched_pages[page.number]}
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
