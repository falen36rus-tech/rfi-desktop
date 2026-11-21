from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from decimal import Decimal
import json
import os
import sys


def _material_catalog_path():
    settings = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'RFI Desktop' / 'nvk_settings.json'
    try:
        configured = json.loads(settings.read_text(encoding='utf-8')).get('materials')
    except (OSError, ValueError, AttributeError):
        configured = None
    if configured:
        return Path(configured)
    base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path.cwd() / 'release_010313/RFI_Desktop'
    return base / 'reference' / 'NVK_Materials.xlsx'


def _catalog_name(value):
    return re.sub(r'[^а-яa-z0-9]', '', value.casefold().replace('ё', 'е'))


def _catalog_ocr_text(value):
    lookalikes = str.maketrans('ABCEHKMOPTXYabcehkmoptxy', 'АВСЕНКМОРТХУавсенкмортху')

    def repair(match):
        word = match[0]
        if re.search('[А-Яа-яЁё]', word) and re.search('[A-Za-z]', word):
            return word.translate(lookalikes)
        return word

    return re.sub(r'[A-Za-zА-Яа-яЁё]+', repair, value)


def _catalog_point(value):
    parts = re.findall(r'(\d+)\s*([A-ZА-Я])\s*\+\s*(\d+(?:[.,]\d+)?)', value.upper())
    if len(parts) != 2:
        return None
    return tuple((int(n), axis.translate(str.maketrans('AB', 'АБ')), Decimal(offset.replace(',', '.')))
                 for n, axis, offset in parts)


@lru_cache(maxsize=2)
def _catalog_index(path, size, modified):
    rows = iter(_nv_rows(path))
    if next(rows, {}).get('F') != 'НаименованиеМатериала':
        raise ValueError('В справочнике материалов нет заголовка «НаименованиеМатериала» в F')
    segments, points, names = defaultdict(list), defaultdict(set), defaultdict(set)
    for number, row in enumerate(rows, 2):
        start, end = (_section_node(row.get(column, '')) for column in ('B', 'C'))
        point_from, point_to = (_catalog_point(row.get(column, '')) for column in ('D', 'E'))
        name = row.get('F', '').strip()
        if name:
            names[name].add(row.get('J', ''))
        if not start or not end:
            continue
        pair = start, end
        segments[pair].append((number, row))
        if point_from and point_to:
            points[point_from, point_to].add(pair)
    return segments, points, names


def _catalog_material(value, choices, size):
    text = _catalog_name(_catalog_ocr_text(value))
    if len(text) < 12:
        return None
    scores = []
    for name, diameters in choices.items():
        if size and any(diameters) and size not in diameters:
            continue
        key = _catalog_name(_catalog_ocr_text(name))
        matcher = SequenceMatcher(None, text, key, autojunk=False)
        if matcher.quick_ratio() < .77:
            continue
        score = matcher.ratio()
        if score >= .77:
            scores.append((score, name))
    scores.sort(reverse=True)
    if scores and scores[0][0] >= .86 and (len(scores) == 1 or scores[0][0] - scores[1][0] >= .08):
        return scores[0][1]
    return None


def _reconcile_catalog(result, path):
    from .material_fields import split_field, field_key
    from .models import Candidate

    stat = path.stat()
    segments, points, names = _catalog_index(str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    candidates = result.candidates
    additions = []

    def suggest(field, value, evidence, location):
        if not value or any(c.field == field and c.value == value for c in (*candidates, *additions)):
            return
        additions.append(Candidate(field, value, list(evidence), True,
                                   'Сверка: «Все материалы NVK», ' + location + '. Проверьте перед принятием.'))

    def work_point(field):
        matches = [c for c in candidates if c.field == 'work_' + field and _catalog_point(c.value)]
        if not matches:
            matches = [c for c in candidates if (part := split_field(c.field))
                       and part[0] == field and _catalog_point(c.value)]
        if len({_catalog_point(c.value) for c in matches}) == 1:
            return matches[0]
        return None

    raw_sections = [c for c in candidates if c.field == 'section']
    pairs = {_section_pair(c.value) for c in raw_sections}
    pairs.discard(None)
    split_pairs = defaultdict(lambda: [set(), set()])
    for c in candidates:
        match = re.fullmatch(r'section_(from|to)(?:__(\d+))?', c.field)
        if match and c.value.strip():
            split_pairs[int(match[2] or 1)][match[1] == 'to'].add(_section_node(c.value))
    for left, right in split_pairs.values():
        if len(left) == len(right) == 1:
            pairs.add((next(iter(left)), next(iter(right))))

    def local_node(value):
        value = re.sub(r'^(?:\d+-)+', '', value)
        return re.sub(r'[^A-ZА-Я0-9]', '', value.translate(str.maketrans('АВЕКМНОРСТХ', 'ABEKMHOPCTX')))

    for number, (left, right) in split_pairs.items():
        if len(left) != 1 or len(right) != 1:
            continue
        suffix = f'__{number}' if number > 1 else ''
        fields = tuple('section_coordinate_' + direction + suffix for direction in ('from', 'to'))
        readings = [[c for c in candidates if c.field == field and _catalog_point(c.value)] for field in fields]
        if bool(readings[0]) == bool(readings[1]):
            continue
        known = 0 if readings[0] else 1
        if len({_catalog_point(c.value) for c in readings[known]}) != 1:
            continue
        source = readings[known][0]
        anchor = _catalog_point(source.value)
        expected = tuple(local_node(next(iter(side))) for side in (left, right))
        options = {}
        for pair, rows in segments.items():
            if tuple(map(local_node, pair)) != expected:
                continue
            for row_number, row in rows:
                if _catalog_point(row.get('DE'[known], '')) != anchor:
                    continue
                column = 'ED'[known]
                value = row.get(column, '').strip()
                if point := _catalog_point(value):
                    options.setdefault(point, (value, row_number, column))
        if len(options) == 1:
            value, row_number, column = next(iter(options.values()))
            from .supplied_fields import normalize_point
            suggest(fields[1 - known], normalize_point(value) or value, source.evidence,
                    f'Лист_1!{column}{row_number}, совпали границы и вторая точка участка')

    start = work_point('coordinates_from')
    end = work_point('coordinates_to')
    exact_rows = []
    if start and end and len(split_pairs) <= 1:
        coordinates = _catalog_point(start.value), _catalog_point(end.value)
        by_point = points.get(coordinates, set())
        if len(by_point) == 1:
            pair = next(iter(by_point))
            exact_rows = [(n, r) for n, r in segments[pair]
                          if tuple(_catalog_point(r.get(k, '')) for k in 'DE') == coordinates]
            labels = {(r['B'].strip(), r['C'].strip()) for _, r in exact_rows}
            if len(labels) == 1:
                candidates = [c for c in candidates if c.field != 'section'
                              and not c.field.startswith(('section_from', 'section_to'))]
                for field, value in zip(('section_from', 'section_to'), next(iter(labels))):
                    number = exact_rows[0][0]
                    suggest(field, value, start.evidence + end.evidence,
                            f'Лист_1!B{number}:E{number}, совпали обе координаты')
                pairs = {pair}

    segment_rows = exact_rows or (segments.get(next(iter(pairs)), []) if len(pairs) == 1 else [])
    if segment_rows:
        for column, field, original in (('D', 'work_coordinates_from', start), ('E', 'work_coordinates_to', end)):
            options = {}
            for number, row in segment_rows:
                value = row.get(column, '').strip()
                if point := _catalog_point(value):
                    options.setdefault(point, (number, value))
            if len(options) == 1:
                point, (number, value) = next(iter(options.items()))
                if original is None or _catalog_point(original.value) != point:
                    suggest(field, value, original.evidence if original else [], f'Лист_1!{column}{number}, совпали обе границы')

    choices = defaultdict(set)
    for _, row in segment_rows:
        if name := row.get('F', '').strip():
            choices[name].add(row.get('J', ''))
    corrected_materials = set()
    for c in candidates:
        parts = split_field(c.field)
        if not parts or parts[0] != 'material':
            continue
        sizes = [item.value for item in candidates if item.field == field_key('material_size', parts[1])]
        diameter = re.match(r'\s*[Ø⌀ДдDd]?\s*(\d+(?:[.,]\d+)?)', sizes[0]) if len(sizes) == 1 else None
        if not diameter:
            diameter = re.search(r'(?:[Ø⌀ДдDd]\s*|\b)(\d+(?:[.,]\d+)?)\s*[×xх]\s*\d', c.value, re.I)
        size = diameter[1].replace(',', '.') if diameter else None
        pool = choices or names
        exact = [name for name in pool if _catalog_name(name) == _catalog_name(c.value)]
        corrected = _catalog_material(c.value, pool, size) if not exact else None
        if not exact and not corrected and segment_rows and size:
            recognized = _listed_material(_catalog_ocr_text(c.value))
            if recognized:
                category = 'труба' if recognized[0] == 'футляр' else recognized[0]
                matching = []
                for name, diameters in choices.items():
                    item = _listed_material(name)
                    if item and item[0] == category and size in diameters:
                        matching.append(name)
                if len(matching) == 1:
                    corrected = matching[0]
        name = corrected or (exact[0] if len(exact) == 1 else None)
        if not name:
            continue
        rows = [(number, row) for number, row in segment_rows if row.get('F', '').strip() == name]
        if corrected:
            location = f'Лист_1!F{rows[0][0]}' if rows else 'совпадение наименования в столбце F'
            c.original_value = c.original_value or c.value
            c.value = name
            c.reason = f'Название уточнено по справочнику «Все материалы NVK», {location}.'
            corrected_materials.add((c.field, _catalog_name(name)))
    seen = set()
    filtered = []
    for c in candidates:
        key = c.field, _catalog_name(c.value)
        if key in corrected_materials:
            if key in seen:
                continue
            seen.add(key)
        filtered.append(c)
    result.candidates = additions + filtered


_extract_before_catalog = extract_document


def extract_document(*args, **kwargs):
    result = _extract_before_catalog(*args, **kwargs)
    if not result.cancelled:
        try:
            _reconcile_catalog(result, _material_catalog_path())
        except (OSError, ValueError, _nv_zip.BadZipFile, _nv_xml.ParseError) as error:
            result.document.warnings.append(f'Справочник материалов NVK: {error}')
    return result
