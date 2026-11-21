"""Acceptance inspection fields for civil works RFI forms."""

import re
from datetime import date
from io import BytesIO

import fitz
from PIL import Image, ImageOps

from .form_parser import _items, _without_overlay_duplicates
from .models import Candidate, Evidence
from .rfi_rules import display_box

CIVIL = 'civil'
NETWORKS = 'networks'
CIVIL_FIELDS = {
    'civil_activity': '№ пункта ПИИ',
    'civil_scope': 'Описание работ по RFI',
    'civil_geometry': 'Оси, координаты и отметки',
    'civil_object': 'Объект / сооружение',
}
CIVIL_CARD = (
    'rfi_number', 'short_code', 'rd_code', 'civil_object', 'civil_geometry',
    'civil_activity', 'work_name', 'civil_scope', 'quality_plan', 'inspection_status',
    'inspection_date', 'inspector', 'inspector_position', 'brigade',
    'inspection_location', 'control_point',
)

_RFI = re.compile(r'\bGCC\s*[-–]\s*CC7\s*[-–]\s*[A-Z0-9]+\s*[-–]\s*ADD\s*\d+\s*[-–]\s*([A-Z]{2})\s*[-–]\s*RFI\s*[-–]\s*(\d{4,9})?', re.I)
_RFI_CAPTION = re.compile(r'^\s*RFI\s*(?:N(?:o\b\.?|[°º])|№|#)', re.I)
_CAPTIONS = {
    'itp': re.compile(r'^\s*(?:ITP\s+activit|(?:№\W*)?пу[ни]кт\w*\s+ПИИ)', re.I),
    'criteria': re.compile(r'^\s*(?:A\s*[cс]{2}[eе]pt[aа]n[cс][eе]\s+[cс]rit[eе]ri[aа]|Критери\w*\s+[пин]ри[её]мки)', re.I),
    'supplied': re.compile(r'^\s*(?:Supplied\s+material|Поставляем\w*\s+материал)', re.I),
}
_BOTTOM = {
    'itp': r'^\s*(?:Applicable\s+documents|Применяем\w*\s+документ)',
    'criteria': r'^\s*(?:Contractor.{0,8}\s+quality\s+control|Точка\s+контроля\s+качеств)',
    'supplied': r'^\s*(?:Result\s+of\s+inspection|Результат\s+инспекц)',
}
_PLAN_LABEL = re.compile(r'^\s*(?:Inspection\s+and\s+Test\s+Plan|(?:№\W*)?Плана?\s+ин[сc][пн]екц\w*\s+и\s+ис[пн]ытан\w*)', re.I)
_PLAN_NUMBER = re.compile(r'\bGCC\s*-\s*CC7\s*-\s*[A-Z0-9]+\s*-\s*\d{5}\s*-\s*QC\s*-\s*PLN\s*-\s*\d{5}(?:\s*[-_]\s*\d{2})?\b', re.I)
_CODE = re.compile(r'^\s*(\d+(?:\s*[.,]\s*\d+)+)(?!\d)')
_RD = re.compile(r'\bGCC\s*[-–]\s*[A-Z0-9]+(?:\s*[-–]\s*[A-Z0-9]+){2,8}\s*[-–]\s*(?:DWG|OD|SHM|SKT)\s*[-–]\s*[0-9OS]{3,7}\b', re.I)
_GEOMETRY = re.compile(r'(?:\b(?:ос[ьяи](?:х)?|отм[ес]\w*|координат\w*|центр\s+круга|диаметр|axes|axis|coordinates|elevation|diameter)\b|\b[оа]тм\.)', re.I)
_SITE = re.compile(r'\b\d{5}\s*[-–]\s*(?:\d{2}\b|[A-ZА-Я]{1,4}\s*[-–])', re.I)
_RUSSIAN = re.compile(r'[а-яё]', re.I)


def civil_field(key):
    return key in CIVIL_CARD or bool(re.fullmatch(r'rd_code__\d+', key))


def _page_items(page):
    return _without_overlay_duplicates(_items(page))


def _rfi_values(items):
    for label in items:
        if not _RFI_CAPTION.match(label.text):
            continue
        if match := _RFI.search(label.text):
            yield match, label, label
            continue
        _, top, right, bottom = label.box
        height = max(4, bottom - top)
        for item in items:
            y = (item.box[1] + item.box[3]) / 2
            if item.box[0] >= right - 2 and top - height <= y <= bottom + height:
                if match := _RFI.search(item.text):
                    yield match, item, label


def selected_profile(document, default=NETWORKS):
    if document.discipline_profile in {CIVIL, NETWORKS}:
        return document.discipline_profile
    for page in document.pages[:2]:
        for match, _, _ in _rfi_values(_page_items(page)):
            discipline = match[1].upper()
            if discipline == 'CI':
                return CIVIL
            if discipline == 'WS':
                return NETWORKS
    if match := _RFI.search(document.name):
        if match[1].upper() == 'CI':
            return CIVIL
        if match[1].upper() == 'WS':
            return NETWORKS
    return default


def _read_form_cell(items, field):
    labels = [item for item in items if _CAPTIONS[field].search(item.text)]
    if not labels:
        return []
    anchor = min(labels, key=lambda item: item.box[0])
    left, top, right, bottom = anchor.box
    height = max(4, bottom - top)
    # Large supplied-material cells centre their caption vertically. The row
    # starts immediately after the inspection-location options.
    if field == 'supplied':
        starts = [item.box[3] for item in items if item.box[3] <= bottom
                  and re.match(r'^\s*(?:Inspection\s+location|Место\s+проведения\s+инспекц)', item.text, re.I)]
        top = max(starts) + 2 if starts else top - height * 3
    else:
        top -= height * (4 if field == 'criteria' else 1)
    ends = [item.box[1] for item in items if item.box[1] > bottom
            and re.search(_BOTTOM[field], item.text, re.I)]
    if field == 'supplied':
        ends.extend(item.box[1] for item in items if item.box[1] > bottom and _result_option(item.text))
    if not ends:
        return []
    end = min(ends)
    return sorted((item for item in items if item not in labels and item.box[0] >= right - 1
                   and top <= (item.box[1] + item.box[3]) / 2 < end
                   and (field != 'supplied' or not _location_option(item.text))),
                  key=lambda item: (item.box[1], item.box[0]))


def _result_option(text):
    return bool(re.search(r'/\s*(?:Принять|Отклонить|Приостановить|Отменить)\b', text, re.I))


def _location_option(text):
    return bool(re.fullmatch(r'\W*(?:склад|площадка|лаборатория|другое)\W*', text, re.I))


def _work_text(text):
    prefix = _CODE.match(text)
    text = (text[prefix.end():] if prefix else text).strip(' .,;:/')
    parts = re.split(r'/|(?<=[a-z])\.\s*(?=[a-z]?[а-яё]{3,})', text, flags=re.I)
    for part in reversed(parts):
        if _russian_line(part):
            part = part.strip(' .,;:/')
            return re.sub(r'\b([ABCEHKMOPTX])(?=[а-яё]{3,})',
                          lambda m: m[1].translate(str.maketrans('ABCEHKMOPTX', 'АВСЕНКМОРТХ')),
                          part, flags=re.I)
    return text


def _civil_work_title(code, activities):
    """Use the bilingual title when its code and English wording both agree."""
    titles = {
        '3.2': (r'earthworks\s+and\s+excavation\s+of\s+the\s+pit\s*bottom',
                'Разработка и выемка грунта дна котлована'),
        '5.6': (r'acceptance\s+and\s+transfer\s+of\s+the\s+completed\s+structure\s+in\s+full\s*scope.*design\s+drawing',
                'Приемка-передача завершенной конструкции в полном объеме согласно рабочему чертежу'),
    }
    if code in titles:
        pattern, title = titles[code]
        if any(re.search(pattern, item.text, re.I) for item in activities):
            return title
    return ''


def _russian_line(text):
    # Exclude English lines that happen to contain one OCR lookalike.
    russian = len(_RUSSIAN.findall(text))
    return (russian >= 4 and bool(re.search(r'[а-яё]{3,}', text, re.I))
            and russian >= len(re.findall(r'[a-z]', text, re.I)) * .45)


def _focused_read(document, page, box, engine, cancel_event):
    if engine is None or not engine.available or 'ocr' not in page.method:
        return None
    if cancel_event is not None and cancel_event.is_set():
        return None
    try:
        with fitz.open(document.path) as pdf:
            source = pdf[page.number - 1]
            rect = fitz.Rect(display_box(page, box)) & source.rect
            if rect.is_empty:
                return None
            angle = (page.rotation + page.ocr_rotation) % 360
            scale = min(6, 3200 / max(rect.width, rect.height))
            pixels = source.get_pixmap(matrix=fitz.Matrix(scale, scale).prerotate(angle),
                                       clip=rect, colorspace=fitz.csRGB, alpha=False)
        img = Image.frombytes('RGB', (pixels.width, pixels.height), pixels.samples)
        buffer = BytesIO()
        ImageOps.expand(img, border=12, fill='white').save(buffer, format='PNG')
        found = engine.recognize_line(buffer.getvalue())
    except (OSError, ValueError, RuntimeError):
        return None
    if found.words:
        return Evidence(document.id, page.number, tuple(rect), found.words[0].text, 'civil-form-ocr')
    return None


def _read_civil_suffix(document, page, item, engine, cancel_event):
    _, y0, x1, y1 = item.box
    height = max(4, y1 - y0)
    width = page.height if (page.rotation + page.ocr_rotation) % 180 else page.width
    box = (x1, y0 - height, min(width * .97, x1 + 70), y1 + height)
    evidence = _focused_read(document, page, box, engine, cancel_event)
    filename_match = _RFI.search(document.name)
    if evidence and re.fullmatch(r'\d{5,8}', evidence.text.strip()):
        digits = evidence.text.strip()
        # Handwriting is prone to plausible substitutions. The filename can
        # corroborate a reading, while the candidate still comes from the PDF.
        if filename_match and filename_match[2] == digits:
            return digits, evidence
    return '', None


def _printed_plan(items):
    for label in items:
        if not _PLAN_LABEL.search(label.text):
            continue
        _, top, right, bottom = label.box
        tolerance = max(4, (bottom - top) * .75)
        for item in items:
            center = (item.box[1] + item.box[3]) / 2
            if item is not label and not (item.box[0] >= right - 2 and top - tolerance <= center <= bottom + tolerance):
                continue
            if number := _PLAN_NUMBER.search(item.text):
                return re.sub(r'\s+', '', number[0]).replace('_', '-').upper(), item.evidence
    return '', None


def _printed_date(items):
    for label in items:
        if not re.match(r'^Date\s+of\s+inspection\b', label.text, re.I):
            continue
        _, top, right, bottom = label.box
        limits = [item.box[0] for item in items if re.match(r'^Time\s+of\s+inspection', item.text, re.I)]
        limit = min(limits, default=right + 180)
        for item in items:
            if not (right <= item.box[0] < limit and top - 3 <= item.box[1] <= bottom + 3):
                continue
            match = re.fullmatch(r'(\d{1,4})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{1,4})', item.text.strip())
            if match:
                first, month, last = match.groups()
                year, day = (first, last) if len(first) == 4 else (last, first)
                if len(year) == 4:
                    try:
                        return date(int(year), int(month), int(day)).strftime('%d.%m.%Y'), item.evidence
                    except ValueError:
                        continue
    return '', None


def _civil_candidates(document, engine=None, cancel_event=None):
    candidates = {}
    drawings = {}

    def add(key, value, evidence, reason):
        if value:
            candidates.setdefault((key, value), Candidate(key, value, evidence, True, reason))

    for page in document.pages:
        if page.method in {'skipped', 'error'} or page.kind == 'diagram':
            continue
        items = _page_items(page)
        cover = any(_RFI_CAPTION.match(item.text) for item in items)
        if not cover:
            continue
        numbers = list(_rfi_values(items))
        complete = [(m, i) for m, i, _ in numbers if m[2]]
        for match, item in complete:
            number = re.sub(r'\s+', '', match[0]).replace('–', '-').upper()
            add('rfi_number', number, [item.evidence], 'Из поля «RFI №»')
        if numbers and not complete:
            match, item, _ = numbers[0]
            if not any(key == 'rfi_number' for key, _ in candidates):
                digits, source = _read_civil_suffix(document, page, item, engine, cancel_event)
                if digits:
                    number = re.sub(r'\s+', '', match[0]).replace('–', '-').upper() + digits
                    add('rfi_number', number, [item.evidence, source], 'Из поля «RFI №»')
        value, evidence = _printed_plan(items)
        add('quality_plan', value, [evidence], 'Из поля «№ плана инспекции и испытаний»')
        value, evidence = _printed_date(items)
        add('inspection_date', value, [evidence], 'Печатная дата из поля «Дата инспекции»')
        activities = _read_form_cell(items, 'itp')
        codes = [(re.sub(r'\s+', '', match[1]).replace(',', '.'), item.evidence)
                 for item in activities if (match := _CODE.match(item.text))]
        for code, evidence in codes:
            add('civil_activity', code, [evidence], 'Из поля «№ пункта ПИИ»')
        works = [item for item in activities if _russian_line(_work_text(item.text))]
        unique_codes = {code for code, _ in codes}
        title = _civil_work_title(next(iter(unique_codes)), activities) if len(unique_codes) == 1 else ''
        if title:
            add('work_name', title, [item.evidence for item in works or activities], 'По коду и тексту поля «№ пункта ПИИ»')
        elif works:
            add('work_name', ' '.join(dict.fromkeys(_work_text(item.text) for item in works)),
                [item.evidence for item in works], 'Русский текст из поля «№ пункта ПИИ»')
        else:
            russian_label = next((item for item in items if re.search(r'пу[ни]кт\w*\s+ПИИ', item.text, re.I)), None)
            plan = next((item for item in items if re.match(r'^GCC-CC7-.*-PLN-\d+', item.text, re.I)), None)
            if russian_label and (activities or plan):
                _, top, _, bottom = russian_label.box
                x0 = min((item.box[0] for item in activities), default=plan.box[0] if plan else 0)
                width = page.height if (page.rotation + page.ocr_rotation) % 180 else page.width
                read = _focused_read(document, page, (max(0, x0 - 3), top - 2, width * .95, bottom), engine, cancel_event)
                if read and _russian_line(_work_text(read.text)):
                    add('work_name', _work_text(read.text), [read], 'Русский текст из поля «№ пункта ПИИ»')
                    if not codes and (match := _CODE.match(read.text)):
                        code = re.sub(r'\s+', '', match[1]).replace(',', '.')
                        add('civil_activity', code, [read], 'Из поля «№ пункта ПИИ»')
        for item in _read_form_cell(items, 'criteria'):
            for match in _RD.finditer(item.text):
                code = re.sub(r'\s+', '', match[0]).replace('–', '-').upper()
                code = re.sub(r'^(GCC-)(ASP|DLM|IOT)(DDD-)', r'\1\2-\3', code)
                stem, serial = code.rsplit('-', 1)
                code = stem + '-' + serial.translate(str.maketrans({'O': '0', 'S': '5'}))
                drawings.setdefault(code, item.evidence)

        supplied = _read_form_cell(items, 'supplied')
        russian = [item for item in supplied if _russian_line(item.text)]
        geometry = [item for item in russian if _GEOMETRY.search(item.text)]
        if not geometry:
            geometry = [item for item in supplied if _GEOMETRY.search(item.text)]
        description = [item for item in supplied if not russian or item in russian or item in geometry]
        if description:
            add('civil_scope', '\n'.join(dict.fromkeys(item.text for item in description)),
                [item.evidence for item in description], 'Из поля «Поставляемый материал, № тэга»')
        if geometry:
            add('civil_geometry', '\n'.join(dict.fromkeys(item.text for item in geometry)),
                [item.evidence for item in geometry], 'Оси и отметки из описания работ')
        objects = [item for item in russian if _SITE.search(item.text) and not _GEOMETRY.search(item.text)]
        if objects:
            item = objects[-1]
            add('civil_object', item.text, [item.evidence], 'Объект из описания работ')
    for index, (code, evidence) in enumerate(drawings.items(), start=1):
        add('rd_code' if index == 1 else f'rd_code__{index}', code, [evidence], 'Из поля «Критерии приёмки»')
    return list(candidates.values())


def apply_civil_form(result, engine=None, cancel_event=None):
    civil = _civil_candidates(result.document, engine, cancel_event)
    owns = {'rfi_number', 'rd_code', 'work_name', *CIVIL_FIELDS}
    owns.update(c.field for c in civil if c.field in {'inspection_date', 'quality_plan'})
    retained = [
        candidate for candidate in result.candidates
        if civil_field(candidate.field)
        and candidate.field not in owns and not candidate.field.startswith('rd_code__')
    ]
    return sorted(civil + retained, key=lambda c: CIVIL_CARD.index('rd_code' if c.field.startswith('rd_code__') else c.field))
