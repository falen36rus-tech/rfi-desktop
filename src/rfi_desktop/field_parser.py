"""Layout-independent, explicit field proposals. Never guess checkbox selection."""
from __future__ import annotations

from collections import OrderedDict
import re

from .form_parser import _items, _label, _without_overlay_duplicates, russian_work_name
from .models import Candidate, Evidence


LABELS = OrderedDict([
    ("rfi_number", r"(?:номер\s+rfi|rfi\s*(?:no\.?|number|№|#)|№\s*rfi)"),
    ("inspection_date", r"(?:дата\s+(?:проверки|фактической\s+инспекции)|actual\s+inspection\s+date|inspection\s+date)"),
    ("inspector_position", r"(?:должность\s+(?:инспектора(?:\s+по\s+качеству)?|инспектора\s+qc)|(?:qc\s+)?inspector(?:'s)?\s+position)"),
    ("inspector", r"(?:инспектор\s+по\s+качеству(?:\s*[-—–:]?\s*фио)?|фио\s+инспектора(?:\s+по\s+качеству)?|(?:qc|quality)\s+inspector(?:\s+name)?)"),
    ("contractor", r"(?:подрядчик|contractor)"),
    ("section", r"(?:участок(?:\s*/\s*система)?|система|section(?:\s*/\s*system)?|system)(?:\s*(?:№|no\.?|number))?"),
    ("coordinates_from", r"(?:координат[аы]\s+(?:от|начала)|coordinates?\s+(?:from|start))"),
    ("coordinates_to", r"(?:координат[аы]\s+(?:до|конца)|coordinates?\s+(?:to|end))"),
    ("quantity_design", r"(?:об[ъь]?[её]м\s+по\s+РД|количество\s+по\s+РД|design\s+quantity)"),
    ("quantity_rfi", r"(?:об[ъь]?[её]м\s+по\s+(?:RFI|РФИ)|количество\s+по\s+(?:RFI|РФИ)|rfi\s+quantity)"),
    ("work_name", r"(?:наименование\s+работ|вид\s+работ|описание\s+работ|описание\s+инспекции\s*/?\s*испытания|work\s+(?:name|description)|description\s+of\s+(?:inspection\s*/\s*test|works?))"),
    ("quality_plan", r"(?:план\s+качества|(?:номер|№)\s*плана\s+инспекци[йи]\s+и\s+испытаний|inspection\s+and\s+test\s+plan(?:\s*(?:no\.?|№))?|itp\s*(?:no\.?|№|number))"),
    ("control_point", r"(?:(?:contractor'?s\s+)?quality\s+control\s+point|точка\s+контроля\s+качества(?:\s+подрядчика)?)"),
    ("inspection_location", r"(?:место\s+(?:проведения\s+)?инспекции|место\s+проверки|inspection\s+location)"),
    ("inspection_status", r"(?:статус\s+проверки|результат\s+(?:инспекции|проверки|испытания)(?:\s*/\s*испытания)?|inspection\s+(?:status|result)|result\s+of\s+inspection(?:\s*/\s*test)?)"),
    ("comments", r"(?:комментарии|комментарий|замечания|comments?)"),
])


def label_field(text):
    text = re.sub(r"\s+", " ", text).strip(" :：=\n")
    for field, pattern in LABELS.items():
        if re.fullmatch(pattern, text, re.I):
            return field
    parts = re.split(r"\s*/\s*", text)
    fields = {label_field(part) for part in parts} if len(parts) > 1 else set()
    return next(iter(fields)) if len(fields) == 1 and None not in fields else None


def field_value(field, text):
    text = re.sub(r"[ \t]+", " ", text).strip(" :：=\n")
    if not text or label_field(text) or _label(text) or len(text) > 3000:
        return None
    if field == "work_name":
        return russian_work_name(text)
    if field in {'quantity_design','quantity_rfi'}:
        from .material_groups import amount
        parsed=amount(text)
        return parsed[0] if parsed else None
    if field in {"coordinates_from", "coordinates_to"}:
        from .supplied_fields import normalize_point, valid_point
        return normalize_point(text) if valid_point(text) else None
    if field == "inspection_date":
        from .rfi_rules import date_value, short_date_value
        return date_value(text) or short_date_value(text)
    if field == "rfi_number":
        return text if re.fullmatch(r"(?:[A-Za-zА-Яа-я0-9]+[-_/])*[A-Za-zА-Яа-я0-9]+", text) else None
    if field == "control_point":
        value = text.upper().strip()
        value=value.translate(str.maketrans({'Н':'H','Ѕ':'S'}))
        return value if value in {'H','W','S','R'} else None
    if field in {"inspection_status", "inspection_location"}:
        # A printed list of choices is not an answer, even if OCR loses its boxes.
        if re.search(r"[□☐☑☒✓✔]", text):
            return None
        options = ({"принято с комментариями": "Принять с комментариями", "accept with comments": "Принять с комментариями",
                    "принять с комментариями": "Принять с комментариями", "принято": "Принять", "принять": "Принять", "accept": "Принять",
                    "отклонено": "Отклонено", "отклонить": "Отклонено", "reject": "Отклонено", "hold": "Приостановлено",
                    "приостановлено": "Приостановлено", "отменено": "Отменено", "cancel": "Отменено"}
                   if field == "inspection_status" else
                   {"shop": "Склад", "склад": "Склад", "site": "Площадка", "площадка": "Площадка",
                    "laboratory": "Лаборатория", "лаборатория": "Лаборатория", "other": "Другое", "другое": "Другое"})
        parts = re.split(r"\s*/\s*", text.casefold())
        values = {options.get(part.strip()) for part in parts}
        if len(values) == 1 and None not in values:
            return values.pop()
        # Free-form locations are allowed, lists of standard options are not.
        if field == "inspection_location" and not re.search(r"shop|site|laboratory|склад|площадка|лаборатория", text, re.I):
            return text
        return None
    return text if re.search(r"[A-Za-zА-Яа-яЁё0-9]", text) else None


def merge_candidates(candidates):
    """One choice per value, retaining evidence from every occurrence/page."""
    output = OrderedDict()
    for candidate in candidates:
        key = candidate.field, candidate.value.strip()
        if key not in output:
            output[key] = candidate
            continue
        target = output[key]
        seen = {(e.document_id, e.page, e.bbox, e.text, e.method) for e in target.evidence}
        for evidence in candidate.evidence:
            token = evidence.document_id, evidence.page, evidence.bbox, evidence.text, evidence.method
            if token not in seen:
                target.evidence.append(evidence)
                seen.add(token)
    return list(output.values())


def parse_explicit_fields(pages):
    output = []
    inline = re.compile(r"(?<![\w])(" + "|".join(LABELS.values()) + r")\s*[:：=]\s*", re.I)
    for page in pages:
        if page.method == 'skipped':
            continue
        items = _without_overlay_duplicates(_items(page))
        anchors = [(item, label_field(item.text)) for item in items
                   if label_field(item.text) or _label(item.text)]

        def emit(field, text, sources):
            value = field_value(field, text)
            if value:
                output.append(Candidate(field, value, [i.evidence for i in sources], True,
                                        "Явно подписанное поле; требуется сверка с оригиналом"))

        # A single OCR fragment or native text line may contain several fields.
        from .extraction import _line_groups
        for group in _line_groups(page.evidence, angle=(page.rotation + page.ocr_rotation) % 360,
                                  width=page.width, height=page.height):
            text = " ".join(e.text for e in group)
            section_range = re.search(r'(?:на\s+участке|участок|section)\s*(?:от\s*)?([A-ZА-ЯЁ]{1,6}\s*\d+)\s*(?:[-—–]|до)\s*([A-ZА-ЯЁ]{1,6}\s*\d+)',text,re.I)
            if section_range:
                output.append(Candidate('section',f'{section_range[1]} — {section_range[2]}',list(group),True,
                                        'Участок явно назван в описании; требуется сверка'))
            section_number = re.search(r'\b(?:участок|участке|section)\s*(?:№|no\.?|#)?\s*(\d{1,4}[A-Za-zА-Яа-я]?)(?![\w+])',text,re.I)
            if section_number:
                output.append(Candidate('section',section_number[1],list(group),True,
                                        'Номер участка явно указан в тексте; требуется сверка'))
            matches = list(inline.finditer(text))
            for index, match in enumerate(matches):
                end = matches[index+1].start() if index+1 < len(matches) else len(text)
                field = label_field(match.group(1))
                value = field_value(field, text[match.end():end]) if field else None
                if value:
                    output.append(Candidate(field, value, list(group), True,
                                            "Значение после явной подписи поля; требуется сверка"))
        for anchor, field in anchors:
            if not field:
                continue
            height = max(8, anchor.box[3] - anchor.box[1])
            same = [i for i, f in anchors if f == field and abs(i.box[0]-anchor.box[0]) < 15
                    and abs(i.box[1]-anchor.box[1]) < 2*height]
            top = min(i.box[1] for i in same)
            bottom = max(i.box[3] for i in same)
            left = max(i.box[2] for i in same)
            boundary = min((i.box[0] for i, f in anchors if f != field and i.box[0] > left
                            and top-height/2 <= (i.box[1]+i.box[3])/2 <= bottom+height/2), default=page.width+page.height)
            nearby = [i for i in items if i not in same and not label_field(i.text) and not _label(i.text)
                      and i.box[0] >= left-1 and i.box[2] <= boundary
                      and top-height/2 <= (i.box[1]+i.box[3])/2 <= bottom+height/2
                      and i.box[0]-left < max(90, page.width*.4)]
            if nearby:
                nearby.sort(key=lambda i: (round(i.box[1]/height), i.box[0]))
                emit(field, " ".join(i.text for i in nearby), same+nearby)
                continue
            # Vertical form layout: a value immediately below its caption.
            next_top = min((i.box[1] for i, _ in anchors if i.box[1] > bottom+1
                            and abs(i.box[0]-anchor.box[0]) < 35), default=bottom+5*height)
            below = [i for i in items if not label_field(i.text) and not _label(i.text)
                     and bottom < i.box[1] < min(next_top, bottom+5*height)
                     and abs(i.box[0]-anchor.box[0]) < 25]
            if below:
                below.sort(key=lambda i: (i.box[1], i.box[0]))
                emit(field, "\n".join(i.text for i in below), [anchor]+below)
    return merge_candidates(output)


def section_candidates(document, rows):
    grouped = OrderedDict()
    for row in rows:
        if row.section.strip():
            grouped.setdefault(row.section.strip(), []).extend(row.evidence or [Evidence(document.id, row.source_page or 1)])
    from .form_parser import parse_coordinate_points, apply_page_sections
    from .models import MaterialRow, DocumentRecord
    for page in document.pages:
        if len(parse_coordinate_points(page, suggest_axes=True)) == 2:
            row = MaterialRow(document_id=document.id, source_page=page.number)
            apply_page_sections(DocumentRecord(id=document.id, pages=[page]), [row])
            if row.section:
                grouped.setdefault(row.section, []).extend(row.evidence)
    return [Candidate("section", value, evidence, True, "Участок из состава работ/схемы; требуется сверка")
            for value, evidence in grouped.items()] + ([Candidate("section", "; ".join(grouped),
                [e for evidence in grouped.values() for e in evidence], True,
                "Сводный перечень всех участков состава работ; требуется сверка")] if len(grouped) > 1 else [])
