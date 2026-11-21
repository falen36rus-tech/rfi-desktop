"""Conservative spatial proposals from explicit form labels and coordinate nodes.

This module does not run OCR, select accepted values, infer checked boxes, or
decide which coordinate node starts a pipeline. Source boxes remain unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import re

from .models import Candidate, Evidence, PageRecord, OMITTED_HEADER_FIELDS


@dataclass
class CoordinatePoint:
    label: str
    value: str
    evidence: list[Evidence]
    warnings: list[str] = field(default_factory=list)


@dataclass
class _Item:
    evidence: Evidence
    box: tuple[float, float, float, float]

    @property
    def text(self):
        return re.sub(r"\s+", " ", self.evidence.text).strip()


_LABELS = {
    "rfi_number": r"(?:rfi\s*(?:no\.?|number|№|#)|№\s*rfi)",
    "inspection_date": r"(?:date\s+of\s+inspection|inspection\s+date|дата\s+(?:инспекции|проверки|осмотра))",
    "issue_date": r"(?:date\s+of\s+issue|issue\s+date|дата\s+выпуска)",
    "contractor": r"(?:contractor|подрядчик)",
    "subcontractor": r"(?:subcontractor|субподрядчик)",
    "section": r"(?:section|участок)",
    "installation": r"(?:unit|установка)",
    "discipline": r"(?:discipline|дисциплина)",
    "quality_plan": r"(?:inspection\s+and\s+test\s+plan\s*(?:no\.?|№)?|№\s*плана\s+инспекций\s+и\s+испытаний|план\s+качества)",
    "work_code": r"(?:itp\s+activity\s*(?:no\.?|№)?|№\s*пункта\s+пии|код\s+работ)",
    # Recognized only as cell boundaries; printed options are never selected.
    "_control": r"(?:contractor'?s\s+quality\s+control\s+point|точка\s+контроля\s+качества\s+подрядчика)",
    "_location": r"(?:inspection\s+location|место\s+проведения\s+инспекции)",
    "_time": r"(?:time\s+of\s+inspection|время\s+инспекции)",
    "_project": r"(?:project\s+name|название\s+проекта)",
    "_person_name": r"(?:name\s*[/ ]?\s*фио|name|фио)",
    "_person_position": r"(?:position\s*[/ ]?\s*должность|position|должность)",
    "_signature": r"(?:signature|подпись)",
    "_participant_date": r"(?:date\s*[/ ]?\s*дата|date|дата)",
    "_participant": r"(?:inspected\s*by|проверено|subcontractor(?:'s)?(?:\s+qc)?|customer(?:'s)?|aqc(?:'s)?(?:\s+representative)?)",
}
_RFI = re.compile(r"\b[A-Z0-9]{2,}(?:-[A-Z0-9]+)+-RFI-\d{3,}(?:[-_][A-Z0-9]+)*\b", re.I)
_POINT = re.compile(r"^(?:\d{1,6}[-–])?(?!(?:DN|PN|SDR|PE|ПЭ|ДН|ДУ|ГОСТ|GOST)\s*[-_]?\s*\d)(?:[A-ZА-ЯЁ]{1,6})\s*[-_]?\s*\d{1,6}$", re.I)
_COORD = re.compile(r"^(?:\d{1,3}\s*([АAБB])\s*\+\s*\d{1,3}[.,]\d{1,4}|([XYNEХУ])\s*[:=]\s*[-+]?\d+(?:[.,]\d+)?)$", re.I)


def _label(text: str) -> str | None:
    text = text.strip(" :：")
    for field, pattern in _LABELS.items():
        if re.fullmatch(pattern, text, re.I):
            return field
    return None


def _reading_box(box, page):
    x0, y0, x1, y1 = box
    angle = (page.rotation + page.ocr_rotation) % 360
    if angle == 90:
        return y0, page.width - x1, y1, page.width - x0
    if angle == 180:
        return page.width - x1, page.height - y1, page.width - x0, page.height - y0
    if angle == 270:
        return page.height - y1, x0, page.height - y0, x1
    return tuple(box)


def _items(page):
    return [_Item(e, _reading_box(e.bbox, page)) for e in page.evidence if e.bbox and e.text.strip()]


def _union(items):
    return (min(i.box[0] for i in items), min(i.box[1] for i in items), max(i.box[2] for i in items), max(i.box[3] for i in items))


def _center_y(item):
    return (item.box[1] + item.box[3]) / 2


def _without_overlay_duplicates(items):
    result = []
    for item in sorted(items, key=lambda i: -len(i.text)):
        area = max(0.001, (item.box[2] - item.box[0]) * (item.box[3] - item.box[1]))
        if any(item.text.casefold() in other.text.casefold()
               and max(0, min(item.box[2], other.box[2]) - max(item.box[0], other.box[0]))
               * max(0, min(item.box[3], other.box[3]) - max(item.box[1], other.box[1])) / area > 0.5
               for other in result):
            continue
        result.append(item)
    return result


def _value(field, text):
    text = text.strip(" :：")
    if field == "rfi_number":
        match = _RFI.fullmatch(text)
        return match.group() if match else text if re.fullmatch(r"\d{3,}", text) else None
    if field in {"inspection_date", "issue_date"}:
        if not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", text):
            return None
        try:
            datetime.strptime(text, "%d.%m.%Y")
        except ValueError:
            return None
        return text
    if field == "quality_plan":
        return text if re.fullmatch(r"[A-Za-zА-Яа-я0-9][A-Za-zА-Яа-я0-9._/-]{3,}", text) else None
    if field == "work_code":
        match = re.match(r"^(\d+(?:\.\d+){0,5})(?:\s|$)", text)
        return match.group(1) if match else None
    if len(text) > 120 or _label(text) or re.search(r"[□☐☑☒]", text):
        return None
    return text if re.search(r"[A-Za-zА-Яа-я0-9]", text) else None


def russian_work_name(text):
    canonical=canonical_work_name(text)
    if canonical:return canonical
    text = re.sub(r"^\s*\d+(?:\.\d+)*\s*[:.)-]?\s*", "", text).strip()
    russian = len(re.findall(r"[А-Яа-яЁё]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if russian < 3:
        return None
    parts = re.split(r"\s*/\s*|\n", text)
    if len(parts) > 1:
        russian_parts = [part.strip() for part in parts if len(re.findall(r"[А-Яа-яЁё]",part)) > len(re.findall(r"[A-Za-z]",part)) and len(re.findall(r"[А-Яа-яЁё]",part))>=3]
        if russian_parts:
            return " ".join(russian_parts)
    if latin > russian:
        # Prefer a Russian part explicitly following the bilingual separator.
        parts = re.split(r"\s*/\s*|\n", text)
        return next((part.strip() for part in parts if len(re.findall(r"[А-Яа-яЁё]",part)) > len(re.findall(r"[A-Za-z]",part)) and len(re.findall(r"[А-Яа-яЁё]",part))>=3), None)
    return text


def canonical_work_name(text):
    """User-approved wording for this specific three-item work description."""
    normalized=re.sub(r'[^а-яёa-z0-9]+',' ',text.casefold())
    required=(r'сварочно\s+монтажн\w*\s+работ',r'укладк\w*\s+трубопровод\w*\s+футляр\w*\s+в\s+транше',
              r'протаскиван\w*\s+трубопровод\w*\s+в\s+футляр',r'укладк\w*\s+трубопровод\w*\s+бестраншейн',r'метод\w*\s+гнб')
    if not all(re.search(pattern,normalized) for pattern in required):return None
    return ('3.2.1. Сварочно-монтажные работы;\n'
            '2. Укладка трубопроводов, футляров в траншею, протаскивание трубопровода в футляры.\n'
            '3. Укладка трубопровода бестраншейным методом, методом ГНБ.')


def parse_form_candidates(pages: list[PageRecord]) -> list[Candidate]:
    """Read an explicit form label and its adjacent right-hand value cell.

    Labels may be bilingual and have no colon. The parser never reads checkbox
    selection, signatures, or a distant value elsewhere on the same page.
    """
    output, seen = [], set()
    for page in pages:
        items = _items(page)
        labels = [(item, _label(item.text)) for item in items if _label(item.text)]
        used = set()
        for index, (item, field) in enumerate(labels):
            if field.startswith("_") or field == "inspection_date" or (field in OMITTED_HEADER_FIELDS and field != "work_code") or index in used:
                continue
            group = [item]
            used.add(index)
            height = max(1, item.box[3] - item.box[1])
            for other_index, (other, other_field) in enumerate(labels):
                if other_index in used or other_field != field:
                    continue
                if abs(other.box[0] - item.box[0]) <= max(12, page.width * 0.025) and abs(_center_y(other) - _center_y(item)) <= height * 2:
                    group.append(other)
                    used.add(other_index)
            box = _union(group)
            right_boundary = float("inf")
            for other, other_field in labels:
                if other_field != field and other.box[0] > box[2] and box[1] - height <= _center_y(other) <= box[3] + height:
                    right_boundary = min(right_boundary, other.box[0])
            possible = _without_overlay_duplicates([
                candidate for candidate in items
                if _label(candidate.text) is None
                and candidate.box[0] >= box[2] - 1
                and candidate.box[2] < right_boundary
                and candidate.box[0] - box[2] <= max(60, page.width * 0.35)
                and box[1] - max(3, height * 0.45) <= _center_y(candidate) <= box[3] + max(3, height * 0.45)
            ])
            lines = []
            for candidate in sorted(possible, key=lambda i: (_center_y(i), i.box[0])):
                line = next((line for line in lines if abs(_center_y(line[0]) - _center_y(candidate)) <= max(3, height * 0.6)), None)
                if line is None:
                    lines.append([candidate])
                else:
                    line.append(candidate)
            for line in lines:
                line.sort(key=lambda i: i.box[0])
                text = " ".join(i.text for i in line)
                value = _value(field, text)
                if value is None:
                    continue
                evidence = [i.evidence for i in group + line]
                key = (field, value, page.number)
                if key not in seen and field not in OMITTED_HEADER_FIELDS:
                    seen.add(key)
                    output.append(Candidate(field=field, value=value, evidence=evidence, needs_review=True,
                                            reason="Предложение из явно подписанной ячейки справа; требуется сверка с оригиналом"))
                if field == "work_code":
                    name = russian_work_name(text[len(value):].strip(" :-"))
                    if name and ("work_name",name,page.number) not in seen:
                        seen.add(("work_name",name,page.number))
                        output.append(Candidate(field="work_name", value=name, evidence=evidence, needs_review=True,
                                                reason="Описание после явно указанного кода пункта; требуется сверка"))
    return output


def parse_coordinate_points(page: PageRecord, *, suggest_axes: bool = False) -> list[CoordinatePoint]:
    """Return complete labelled T/Т nodes, without assigning start or end.

    Both compound coordinates must be directly below the label, have different
    axes, and not lie below another labelled point. Ambiguous OCR is omitted.
    """
    if page.method == 'skipped':
        return []
    items = _without_overlay_duplicates(_items(page))
    labels = [item for item in items if _POINT.fullmatch(item.text)]
    corrections = {}
    coords = []
    for item in items:
        text = item.text
        if not _COORD.fullmatch(text) and suggest_axes:
            # A proposal under a known coordinate label, never an invisible OCR fix.
            match = re.fullmatch(r"(\d{1,3})5\s*\+\s*(\d{1,3}[.,]\d{1,4})", text)
            if match:
                corrections[id(item)] = (f"{match[1]}Б+{match[2]}", f"Проверьте ось: OCR «{text}», предложено «{match[1]}Б+{match[2]}»")
        if _COORD.fullmatch(text) or id(item) in corrections:
            coords.append(item)
    output = []
    for label in labels:
        height = max(1, label.box[3] - label.box[1])
        center_x = (label.box[0] + label.box[2]) / 2
        nearby = [coord for coord in coords
                  if coord.box[1] >= label.box[3] - height * 0.3
                  and coord.box[3] <= label.box[3] + max(50, height * 5)
                  and abs((coord.box[0] + coord.box[2]) / 2 - center_x) <= max(25, (coord.box[2] - coord.box[0]) * 0.6)]
        nearby.sort(key=lambda i: i.box[1])
        if len(nearby) != 2:
            continue
        values = [corrections.get(id(coord), (coord.text, ""))[0] for coord in nearby]
        axes = [next(group for group in _COORD.fullmatch(value).groups() if group).upper().replace("А", "A").replace("Б", "B").replace("Х", "X").replace("У", "Y") for value in values]
        if len(set(axes)) != 2:
            continue
        if abs(nearby[0].box[0] - nearby[1].box[0]) > max(12, height * 1.5):
            continue
        if any(other is not label and label.box[3] < other.box[1] < nearby[-1].box[3]
               and abs((other.box[0] + other.box[2]) / 2 - center_x) < max(30, height * 3) for other in labels):
            continue
        # A coordinate must have a unique nearby labelled owner; overlapping
        # nodes do not become two apparently valid proposals.
        if any(other is not label and abs(_center_y(other) - _center_y(label)) < height * 2
               and abs((other.box[0] + other.box[2]) / 2 - center_x) < max(30, height * 3) for other in labels):
            continue
        output.append(CoordinatePoint(label.text, "; ".join(values),
                                      [label.evidence] + [coord.evidence for coord in nearby],
                                      [corrections[id(coord)][1] for coord in nearby if id(coord) in corrections]))
    return output


def apply_page_sections(document, rows):
    """Populate proposals on the same page only; preserve manual values and review state."""
    for page in document.pages:
        if page.method == 'skipped':
            continue
        from .field_parser import parse_explicit_fields
        context = parse_explicit_fields([page])
        for field in ("section", "work_name"):
            values = {c.value for c in context if c.field == field}
            if len(values) == 1:
                for row in rows:
                    if row.document_id == document.id and row.source_page == page.number and not row.reviewed and not getattr(row, field):
                        if field == "work_name" and row.work_name_origin == "manual":
                            continue
                        setattr(row, field, next(iter(values)))
                        if field == "work_name":
                            row.work_name_origin = "page"
                            row.original_values["work_name"] = row.work_name
                        row.evidence.extend(e for c in context if c.field == field for e in c.evidence)
        # Explicit range captions can contain both coordinate pairs in one line.
        axis = r"\d{1,3}\s*[АAБB]\s*\+\s*\d{1,3}[.,]\d{1,4}"
        pair = rf"{axis}\s*/\s*{axis}"
        inline = re.compile(rf"(?:участк[ае]|section)\s*(?:от\s*)?([A-ZА-ЯЁ]{{1,6}}\s*\d+)\s*(?:[-—–]|до)\s*([A-ZА-ЯЁ]{{1,6}}\s*\d+).{{0,30}}?(?:координат\w*|coordinates)\s*:\s*({pair})\s*;\s*({pair})", re.I)
        ranges = [(match, item.evidence) for item in _items(page) for match in inline.finditer(item.text)]
        for row in rows:
            if row.document_id != document.id or row.source_page != page.number or row.reviewed:
                continue
            matches = [(match, source) for match, source in ranges
                       if not row.section or all(re.search(r"(?<!\w)"+re.escape(label.upper().replace("Т", "T"))+r"(?!\d)", row.section.upper().replace("Т", "T")) for label in match.group(1,2))]
            if len(matches) == 1:
                match, source = matches[0]
                row.section = row.section or f"{match[1]} — {match[2]}"
                row.coordinates_from = row.coordinates_from or match[3]
                row.coordinates_to = row.coordinates_to or match[4]
                row.evidence.append(source)
        points = parse_coordinate_points(page, suggest_axes=True)
        unique = {point.label.upper().replace("Т", "T").replace(" ", ""): point for point in points}
        if len(unique) < 2:
            continue
        keys = list(unique)
        explicit = None
        pairs = []
        text = re.sub(r"Т(?=\s*-?\s*\d)", "T", page.text.upper())
        for first in keys:
            for second in keys:
                if first == second:
                    continue
                if re.search(r"(?<!\w)(?:ОТ\s+)?" + re.escape(first) + r"\s*(?:ДО|—|–|-)\s*" + re.escape(second) + r"(?!\d)", text):
                    pairs.append((first, second))
                    explicit = (first, second)
        if len(unique) == 2 and not pairs:
            pairs = [tuple(sorted(keys, key=lambda key: (re.sub(r"\d+", "", key), int(re.search(r"\d+$", key)[0]))))]
        if not pairs:
            continue
        for row in rows:
            if row.document_id != document.id or row.source_page != page.number or row.reviewed:
                continue
            possible = [pair for pair in pairs if all(re.search(r"(?<!\w)"+re.escape(key)+r"(?!\d)", row.section.upper().replace("Т", "T")) for key in pair)] if row.section and len(pairs) > 1 else pairs
            if len(possible) != 1:
                continue
            start, end = (unique[key] for key in possible[0])
            reason = "Направление взято из явной надписи участка." if explicit else "Предложение направления по порядку маркировок; сверьте начало и конец со схемой."
            warnings = [reason, *start.warnings, *end.warnings]
            if row.coordinates_from and row.coordinates_to and row.section:
                continue
            row.section = row.section or f"{start.label} — {end.label}"
            row.coordinates_from = row.coordinates_from or start.value
            row.coordinates_to = row.coordinates_to or end.value
            row.evidence.extend([*start.evidence, *end.evidence,
                                 Evidence(document.id, page.number, None, " ".join(warnings), "section-proposal")])
            row.reviewed = False
            for warning in warnings:
                if warning not in page.warnings:
                    page.warnings.append(warning)
