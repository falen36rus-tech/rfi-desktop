"""Civil work catalogue and shortened design-document codes."""

from functools import lru_cache
from pathlib import Path
import sys
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

CIVIL_WORKS_FILE = 'Виды работ и код.xlsx'
REMOVED_CIVIL_FIELDS = frozenset({'civil_activity', 'civil_scope', 'civil_object'})
CIVIL_FIELDS = {key: label for key, label in CIVIL_FIELDS.items() if key not in REMOVED_CIVIL_FIELDS}
CIVIL_CARD = tuple(key for key in CIVIL_CARD if key not in REMOVED_CIVIL_FIELDS)


def civil_reference_directory():
    root = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path.cwd()
    if root.parent.name.startswith('release_') and (root.parent.parent / 'civil_reference').is_dir():
        return root.parent.parent / 'civil_reference'
    return root / 'civil_reference'


def _work_catalog_file():
    path = civil_reference_directory() / CIVIL_WORKS_FILE
    if not path.is_file() and getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent / 'civil_reference' / CIVIL_WORKS_FILE
    return path


def _civil_work_code(text):
    match = _CODE.match(text)
    return re.sub(r'\s+', '', match[1]).replace(',', '.') if match else ''


@lru_cache(maxsize=4)
def _read_civil_work_catalog(path, size, modified):
    from .extraction import _nv_rows

    values = {}
    ambiguous = set()
    for row in _nv_rows(path):
        label = ' '.join(row.get('A', '').split())
        title = ' '.join(row.get('B', '').split())
        code = _civil_work_code(label)
        if not code or not title:
            continue
        display_code = code + label[_CODE.match(label).end():].rstrip('.').rstrip()
        if display_code != code and label.endswith('.'):
            display_code += '.'
        value = f'{display_code} {title}'
        if code in values and values[code] != value:
            ambiguous.add(code)
        values[code] = value
    return {code: value for code, value in values.items() if code not in ambiguous}


def _catalog_titles(document):
    path = _work_catalog_file()
    try:
        stat = path.stat()
        return _read_civil_work_catalog(str(path), stat.st_size, stat.st_mtime_ns)
    except (OSError, ValueError, KeyError, BadZipFile, ParseError) as error:
        message = f'Справочник видов работ общестроя: {error}'
        if message not in document.warnings:
            document.warnings.append(message)
        return {}


def _civil_activity_sources(document, page, items, titles, engine, cancel_event):
    lines = _read_form_cell(items, 'itp')
    readings = [(code, item.evidence) for item in lines if (code := _civil_work_code(item.text)) in titles]
    if readings:
        return readings
    width = page.height if (page.rotation + page.ocr_rotation) % 180 else page.width
    boxes = [(max(0, item.box[0] - 4), item.box[1], min(width, item.box[0] + 58), item.box[3])
             for item in lines[:2]]
    if not boxes:
        label = next((item for item in items if _CAPTIONS['itp'].search(item.text)), None)
        plan = next((item for item in items if _PLAN_NUMBER.search(item.text)), None)
        if label is not None and plan is not None:
            start = max(0, plan.box[0] - 4)
            boxes.append((start, label.box[1] - 3, min(width, start + 60), label.box[3] + 3))
    for box in boxes:
        source = _focused_read(document, page, box, engine, cancel_event)
        if source and (code := _civil_work_code(source.text)) in titles:
            return [(code, source)]
    return []


def _civil_candidates(document, engine=None, cancel_event=None):
    candidates = {}
    drawings = {}
    titles = _catalog_titles(document)

    def add(key, value, evidence, reason):
        if value:
            candidates.setdefault((key, value), Candidate(key, value, evidence, True, reason))

    for page in document.pages:
        if page.method in {'skipped', 'error'} or page.kind == 'diagram':
            continue
        items = _page_items(page)
        if not any(_RFI_CAPTION.match(item.text) for item in items):
            continue

        numbers = list(_rfi_values(items))
        complete = [(match, item) for match, item, _ in numbers if match[2]]
        for match, item in complete:
            number = re.sub(r'\s+', '', match[0]).replace('–', '-').upper()
            add('rfi_number', number, [item.evidence], 'Из поля «RFI №»')
        if numbers and not complete and not any(key == 'rfi_number' for key, _ in candidates):
            match, item, _ = numbers[0]
            digits, source = _read_civil_suffix(document, page, item, engine, cancel_event)
            if digits:
                number = re.sub(r'\s+', '', match[0]).replace('–', '-').upper() + digits
                add('rfi_number', number, [item.evidence, source], 'Из поля «RFI №»')

        plan, evidence = _printed_plan(items)
        add('quality_plan', plan, [evidence], 'Из поля «№ плана инспекции и испытаний»')
        if titles:
            for code, evidence in _civil_activity_sources(document, page, items, titles, engine, cancel_event):
                add('work_name', titles[code], [evidence], 'Из справочника общестроя по номеру пункта ПИИ')

        for item in _read_form_cell(items, 'criteria'):
            for match in _RD.finditer(item.text):
                code = re.sub(r'\s+', '', match[0]).replace('–', '-').upper()
                code = re.sub(r'^(GCC-)(ASP|DLM|IOT)(DDD-)', r'\1\2-\3', code)
                drawings.setdefault(code.rsplit('-', 2)[0], item.evidence)

        supplied = _read_form_cell(items, 'supplied')
        geometry = [item for item in supplied if _GEOMETRY.search(item.text)]
        geometry = [item for item in geometry if _russian_line(item.text)] or geometry
        if geometry:
            add('civil_geometry', '\n'.join(dict.fromkeys(item.text for item in geometry)),
                [item.evidence for item in geometry], 'Оси и отметки из описания работ')

    for index, (code, evidence) in enumerate(drawings.items(), start=1):
        add('rd_code' if index == 1 else f'rd_code__{index}', code, [evidence], 'Из поля «Критерии приёмки»')
    return list(candidates.values())
