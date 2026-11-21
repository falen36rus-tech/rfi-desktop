"""Conservative PDF extraction with page-level failures and traceable proposals.

Every extracted value and material is a proposal requiring review. Bounding boxes
are PDF points on the displayed, rotated page (never construction coordinates).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
from pathlib import Path
import re
import threading
from typing import Callable, Iterable
from uuid import uuid4

from .models import Candidate, DocumentRecord, Evidence, MaterialRow, PageRecord, Project
from .ocr import LocalOCREngine, OCRCancelled, OCRUnavailable
from .page_cache import load_page, save_page, load_screen, save_screen

Progress = Callable[[int, int, str], None]


@dataclass
class DocumentExtraction:
    document: DocumentRecord
    candidates: list[Candidate] = field(default_factory=list)
    rows: list[MaterialRow] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    cancelled: bool = False


def _cancelled(event) -> bool:
    return event is not None and event.is_set()


def _notify(callback, done, total, message):
    if callback:
        callback(done, total, message)


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _bbox_union(boxes):
    boxes = [box for box in boxes if box is not None]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _display_bbox(rect, rotation_matrix):
    import fitz
    box = fitz.Rect(rect) * rotation_matrix
    return tuple(float(x) for x in box)


def _native_evidence(page, document_id, number, rotation_matrix):
    evidence = []
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = _clean(span.get("text"))
                if text:
                    evidence.append(Evidence(document_id, number, _display_bbox(span["bbox"], rotation_matrix), text, "pdf-text"))
    return evidence


def _reading_bbox(box, angle=0, width=0, height=0):
    x0, y0, x1, y1 = box
    if angle == 90:
        return (y0, width - x1, y1, width - x0)
    if angle == 180:
        return (width - x1, height - y1, width - x0, height - y0)
    if angle == 270:
        return (height - y1, x0, height - y0, x1)
    return box


def _line_groups(evidence: list[Evidence], tolerance=4.0, *, angle=0, width=0, height=0):
    """Group horizontal display fragments; preserve all source rectangles."""
    groups = []
    def box(e):
        return _reading_bbox(e.bbox, angle, width, height)
    for item in sorted((e for e in evidence if e.bbox), key=lambda e: ((box(e)[1] + box(e)[3]) / 2, box(e)[0])):
        center = (box(item)[1] + box(item)[3]) / 2
        if groups and abs(groups[-1][0] - center) <= tolerance:
            groups[-1][1].append(item)
        else:
            groups.append([center, [item]])
    return [sorted(items, key=lambda e: box(e)[0]) for _, items in groups]


def _text_from_evidence(evidence, **orientation):
    return "\n".join(" ".join(item.text for item in line) for line in _line_groups(evidence, **orientation))


def _deduplicate_evidence(items):
    result = []
    seen = set()
    for item in items:
        box = item.bbox or (0, 0, 0, 0)
        key = (item.page, _clean(item.text).casefold(), round((box[0] + box[2]) / 6), round((box[1] + box[3]) / 6))
        if key not in seen:
            seen.add(key)
            result.append(item)
    # Overlapping tiles can read a clipped prefix as well as the complete line.
    # Suppress only a spatially contained, literal fragment, not disagreements.
    def compact(text):
        return re.sub(r"\W+", "", text.casefold())
    filtered = []
    for item in result:
        a, text = item.bbox, compact(item.text)
        if not a or not text:
            filtered.append(item)
            continue
        area = max(.01, (a[2]-a[0]) * (a[3]-a[1]))
        redundant = False
        for other in result:
            b, longer = other.bbox, compact(other.text)
            if other is item or other.page != item.page or not b or len(longer) < len(text) * 1.35 or text not in longer:
                continue
            overlap = max(0, min(a[2],b[2])-max(a[0],b[0])) * max(0,min(a[3],b[3])-max(a[1],b[1]))
            if overlap / area >= .7:
                redundant = True
                break
        if not redundant:
            filtered.append(item)
    return filtered


def _requires_ocr(page, evidence, force):
    text = "".join(e.text for e in evidence)
    if force or len(text.strip()) < 50 or text.count("\ufffd") > max(2, len(text) * 0.02):
        return True
    # A text watermark/header does not make the scanned body searchable.
    area = page.rect.width * page.rect.height
    try:
        return any((image["bbox"][2] - image["bbox"][0]) * (image["bbox"][3] - image["bbox"][1]) > area * 0.08
                   for image in page.get_image_info())
    except (ValueError, RuntimeError, KeyError):
        return False


def _ocr_page(page, engine, document_id, number, rotation_matrix, cancel_event, progress, done, total,
              dpi=200, tile_pixels=1600, overlap_pixels=140, max_tiles=None, image_rotation=0):
    """Render bounded clips instead of allocating a giant engineering drawing."""
    import fitz
    scale = dpi / 72
    extent = tile_pixels / scale
    stride = (tile_pixels - overlap_pixels) / scale
    rect = page.rect
    nx = max(1, math.ceil(max(0, rect.width - extent) / stride) + 1)
    ny = max(1, math.ceil(max(0, rect.height - extent) / stride) + 1)
    warnings, evidence = [], []
    failed, processed = False, 0
    if max_tiles is not None and nx * ny > max_tiles:
        warnings.append(f"Страница {number}: слишком большой лист ({nx * ny} фрагментов); обработка ограничена {max_tiles}, требуется проверка")
        failed = True
    for y in range(ny):
        for x in range(nx):
            if max_tiles is not None and processed >= max_tiles:
                return _deduplicate_evidence(evidence), warnings, True
            if _cancelled(cancel_event):
                warnings.append(f"Страница {number}: OCR отменено; сохранены завершенные фрагменты")
                return _deduplicate_evidence(evidence), warnings, True
            clip = fitz.Rect(x * stride, y * stride, min(rect.width, x * stride + extent), min(rect.height, y * stride + extent))
            _notify(progress, done, total, f"Страница {number}: OCR фрагмент {processed + 1}/{min(nx * ny, max_tiles) if max_tiles is not None else nx * ny}")
            try:
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False, colorspace=fitz.csRGB)
                image_bytes = pix.tobytes("png")
                if image_rotation:
                    import io
                    from PIL import Image
                    with Image.open(io.BytesIO(image_bytes)) as image:
                        rotated = image.rotate(image_rotation, expand=True)
                        buffer = io.BytesIO()
                        rotated.save(buffer, format="PNG")
                        image_bytes = buffer.getvalue()
                result = engine.recognize(image_bytes, cancel_event=cancel_event)
                for word in result.words:
                    box_pixels = word.bbox
                    if image_rotation:
                        # Invert the exact 90-degree tile rotation in pixels.
                        rotated_width = pix.height if image_rotation in (90, 270) else pix.width
                        rotated_height = pix.width if image_rotation in (90, 270) else pix.height
                        box_pixels = _reading_bbox(box_pixels, (-image_rotation) % 360, rotated_width, rotated_height)
                    # Pixmap x/y include integer rounding of the clip boundary.
                    box = tuple((value + (pix.x if i % 2 == 0 else pix.y)) / scale for i, value in enumerate(box_pixels))
                    evidence.append(Evidence(document_id, number, _display_bbox(box, rotation_matrix), word.text,
                                             f"ocr;score={word.confidence:.3f}"))
                for warning in result.warnings:
                    if "ниже" in warning:
                        warnings.append(f"Страница {number}, фрагмент {processed + 1}: {warning}")
            except OCRCancelled:
                warnings.append(f"Страница {number}: OCR отменено; сохранены завершенные фрагменты")
                return _deduplicate_evidence(evidence), warnings, True
            except Exception as exc:
                failed = True
                warnings.append(f"Страница {number}, фрагмент {processed + 1}: OCR не выполнено ({type(exc).__name__}: {exc})")
            processed += 1
    if not evidence:
        warnings.append(f"Страница {number}: OCR не извлекло текста; нужна ручная проверка")
        failed = True
    return _deduplicate_evidence(evidence), warnings, failed


_RFI_ID = re.compile(r"\b[A-Z]{2,}[A-Z0-9]*(?:-[A-Z0-9]{1,}){1,}-RFI-\d{3,}(?:[-_][A-Z0-9]+)*\b", re.I)
_LABELS = {
    "work_name": r"(?:work\s+(?:description|name)|наименование\s+работ|вид\s+работ)",
    "section": r"(?:участок|section|система|system)",
    "contractor": r"(?:contractor|подрядчик)",
}


def candidates_from_pages(pages: list[PageRecord]) -> list[Candidate]:
    candidates = []
    seen = set()
    numbered = {}
    for page in pages:
        orientation = dict(angle=(page.rotation + getattr(page, "ocr_rotation", 0)) % 360, width=page.width, height=page.height)
        for group in _line_groups(page.evidence, **orientation):
            line = " ".join(e.text for e in group)
            for match in _RFI_ID.finditer(line):
                value = match.group().upper()
                key = ("rfi_number", value)
                supporting = [e for e in group if match.group().casefold() in e.text.casefold()] or list(group)
                if key not in seen:
                    candidate = Candidate("rfi_number", value, list(supporting), True, "Номер найден в тексте; проверить символы и актуальность документа")
                    candidates.append(candidate)
                    numbered[key] = candidate
                    seen.add(key)
                elif key in numbered:
                    numbered[key].evidence.extend(e for e in supporting if e not in numbered[key].evidence)
            for name, pattern in _LABELS.items():
                # Only explicit label/value pairs; never infer checked status
                # from a printed list of possible statuses or an empty signature.
                match = re.search(rf"(?:^|\s){pattern}\s*[:：=]\s*(\S.{{0,180}})$", line, re.I)
                if not match:
                    continue
                value = _clean(match.group(1))
                if name == "revision" and not re.fullmatch(r"[A-Za-zА-Яа-я0-9._/-]{1,12}", value):
                    continue
                key = (name, value.casefold())
                if key not in seen and value:
                    candidates.append(Candidate(name, value, list(group), True, "Предложение по явной подписи поля; требуется сверка с оригиналом"))
                    seen.add(key)
    return candidates


def _quantity(text):
    value = _clean(text).replace("\u00a0", " ")
    return value if re.fullmatch(r"(?:\d+|\d{1,3}(?: \d{3})+)(?:[.,]\d+)?", value) else ""


def _quantity_and_unit(text):
    value = _clean(text)
    if "|" in value:
        # A detected line can span the size/quantity grid border. Require an
        # explicit separator and a complete quantity/unit tail, preserve source.
        tail = value.rsplit("|", 1)[-1].strip()
        if tail:
            value = tail
    pure = _quantity(value)
    if pure:
        return pure, ""
    match = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(pcs?|шт|m[²³23]?|м[²³23]?|kg|кг|компл|sets?|т|t|л|l)(?:\.?\s*[/\\]\s*[A-Za-zА-Яа-я.]+)?\.?", value, re.I)
    return (match.group(1), match.group(2)) if match else ("", "")


def _unit(text):
    value = _clean(text).rstrip(".")
    equivalents = {"pcs": "шт", "pc": "шт", "шт": "шт", "штук": "шт", "set": "компл", "компл": "компл",
                   "m": "м", "м": "м", "m2": "м²", "m²": "м²", "м2": "м²", "м²": "м²",
                   "m3": "м³", "m³": "м³", "м3": "м³", "м³": "м³", "kg": "кг", "кг": "кг",
                   "t": "т", "т": "т", "l": "л", "л": "л"}
    parts = [part.strip().rstrip(".").casefold() for part in re.split(r"[/\\]", value)]
    normalized = [equivalents.get(part) for part in parts]
    return normalized[0] if normalized and normalized[0] and all(item == normalized[0] for item in normalized) else ""


def _diameter(text):
    match = re.search(r"(?:[Ø⌀Фф]|\b(?:DN|D|Ду|ДН|диаметр)\s*[:=]?\s*)(\d+(?:[.,]\d+)?)", text, re.I)
    if not match and re.search(r"труб|pipe|футляр|case|отвод|elbow|переход|reducer", text, re.I):
        match = re.search(r"(?<!\d)(\d{2,4}(?:[.,]\d+)?)\s*[xх×]\s*\d", text)
    return match.group(1) if match else ""


def _header_columns(row):
    result = {}
    for index, cell in enumerate(row):
        text = _clean(cell).casefold()
        if re.search(r"наименование|наим\.|\bматериал(?:ы)?\b|изделие|description|\bmaterials?\b|\bname\b", text):
            result.setdefault("name", index)
        if re.search(r"ед\.?\s*(?:изм|измер)|^ед\.?$|\bunit\b|\buom\b|единиц", text):
            result.setdefault("unit", index)
        if re.search(r"кол[ -]?(?:во|ич)|^кол\.?$|^к[- ]?во$|quantity|\bq[- ]?ty\b|об[ъь]ем", text):
            if re.search(r"rfi|факт|actual", text):
                result["rfi"] = index
            elif re.search(r"рд|design|project|проект", text):
                result["design"] = index
            else:
                result.setdefault("quantity", index)
        for key, pattern in {
            "diameter": r"диаметр|\bdn\b|\bду\b|\bsize\b|размер",
            "section": r"участок|\bsection\b|система|\bsystem\b",
            "work_name": r"наименование\s+работ|вид\s+работ|work\s+(?:name|description)",
            "coordinates_from": r"координат.{0,15}(?:от|начал)|(?:start|from)\s+coordinates?",
            "coordinates_to": r"координат.{0,15}(?:до|кон)|(?:end|to)\s+coordinates?",
        }.items():
            if re.search(pattern, text):
                result[key] = index
                if key == "work_name" and result.get("name") == index:
                    result.pop("name")
    return result


def _context_quantity_side(document_name, page_text):
    if "-spe-" in document_name.casefold():
        return "design"
    # An RFI can include design tables; do not assume that its generic quantity
    # column describes actual installed work. Preserve it only in source text.
    return ""


def _row_from_cells(cells, columns, evidence, document_id, page_number, side, *, parent_name=""):
    def get(key):
        index = columns.get(key)
        return _clean(cells[index]) if index is not None and index < len(cells) else ""
    name = get("name")
    if parent_name and (not name or re.match(r"^(?:[øØ⌀Фф]|DN|Д[Нну])\s*\d", name)):
        name = f"{parent_name}; {name}".rstrip("; ")
    if len(name) < 3 or not re.search(r"[A-Za-zА-Яа-я]{3}", name):
        return None
    if re.search(r"наименование|description|итого|total|подпис|signature", name, re.I):
        return None
    raw = get("quantity")
    if not raw:
        raw = " / ".join(dict.fromkeys(value for value in (get("design"),get("rfi")) if value))
    detected, embedded_unit = _quantity_and_unit(raw)
    unit = _unit(get("unit")) or _unit(embedded_unit)
    design, actual = _quantity(get("design")), _quantity(get("rfi"))
    if side == "design" and not design:
        design = detected
    # A table with explicit material/name + quantity/unit headers can propose a
    # material even when quantity allocation remains unknown.
    ambiguous_numeric = bool(raw)
    if not (unit or design or actual or ambiguous_numeric):
        return None
    size = get("diameter")
    diameter = _diameter(size) or (re.match(r"\s*(\d+(?:[.,]\d+)?)(?:\s*[xх×]|\s*$)", size).group(1)
                                 if re.match(r"\s*(\d+(?:[.,]\d+)?)(?:\s*[xх×]|\s*$)", size) else "")
    from .form_parser import russian_work_name
    return MaterialRow(document_id=document_id, material=name, diameter=diameter or _diameter(name), unit=unit,
                       section=get("section"), work_name=russian_work_name(get("work_name")) or "",
                       coordinates_from=get("coordinates_from"), coordinates_to=get("coordinates_to"),
                       quantity_detected=detected or raw, source_page=page_number,
                       evidence=evidence, reviewed=False)


def _native_tables(page, document_id, number, rotation_matrix, document_name, page_text, parent_context=None):
    output = []
    parent_context = parent_context if parent_context is not None else {}
    side = _context_quantity_side(document_name, page_text)
    tables = page.find_tables().tables
    for table in tables:
        data = table.extract()
        columns, header_index = {}, -1
        for index, row in enumerate(data):
            found = _header_columns(row)
            if "name" in found and any(k in found for k in ("unit", "quantity", "design", "rfi")):
                columns, header_index = found, index
                break
        if header_index < 0:
            continue
        for index, cells in enumerate(data[header_index + 1:], header_index + 1):
            boxes = [c for c in table.rows[index].cells if c]
            bbox = _display_bbox(_bbox_union(boxes) or table.bbox, rotation_matrix)
            evidence = [Evidence(document_id, number, bbox, " | ".join(_clean(c) for c in cells), "pdf-table")]
            name = _clean(cells[columns["name"]])
            dimension = bool(re.match(r"^(?:[øØ⌀Фф]|DN|Д[Нну])\s*\d", name))
            if name and not dimension and re.search(r"[A-Za-zА-Яа-я]{3}", name) and not re.search(r"наименование|description|signature|подпис", name, re.I):
                parent_context["name"] = name
                parent_context["evidence"] = evidence
            inherited = parent_context.get("name", "") if dimension or not name else ""
            if inherited:
                evidence = list(parent_context.get("evidence", [])) + evidence
            row = _row_from_cells(cells, columns, evidence, document_id, number, side, parent_name=inherited)
            if row:
                output.append(row)
    return output


def is_support_page(page_record):
    """Keep incoming-control and welding-log attachments as sources, not work rows."""
    return bool(re.search(r"акт\s*вк\b|предъявлен\w*\s+входному\s+контролю|журнал\s+сварочн", page_record.text[:7000], re.I))


def _rows_from_positioned_text(page_record, document_id, document_name):
    """Propose OCR table rows anchored by explicit quantity cells.

    A description without a quantity anchor is not turned into a material row.
    This prevents footer/schematic annotations from becoming invented materials.
    """
    orientation = dict(angle=(page_record.rotation + getattr(page_record, "ocr_rotation", 0)) % 360,
                       width=page_record.width, height=page_record.height)
    def box(e):
        return _reading_bbox(e.bbox, **orientation)
    def center(e):
        b = box(e)
        return ((b[0]+b[2])/2, (b[1]+b[3])/2)
    items = [e for e in page_record.evidence if e.bbox]
    names = [e for e in items if re.search(r"description|наименование|описание", e.text, re.I)]
    quantities = [e for e in items if re.search(r"quantity|\bqty\b|кол[и -]*(?:во|чество)", e.text, re.I)]
    rows = []
    side = _context_quantity_side(document_name, page_record.text)
    used_headers = []
    for name_header in sorted(names, key=lambda e: -len(e.text)):
        nearby = [e for e in quantities if center(e)[0] > center(name_header)[0]+20 and abs(center(e)[1]-center(name_header)[1]) < 30]
        if not nearby:
            continue
        qty_header = min(nearby, key=lambda e: abs(center(e)[1]-center(name_header)[1]))
        header_y = max(box(name_header)[3], box(qty_header)[3])
        if any(abs(header_y-y) < 25 for y in used_headers):
            continue
        used_headers.append(header_y)
        name_x, qty_x = center(name_header)[0], center(qty_header)[0]
        name_left = max(0, min(box(name_header)[0]-20, name_x-80))
        columns = {"name": name_x, "quantity": qty_x}
        for e in items:
            x,y = center(e)
            if abs(y-center(name_header)[1]) > 25 or not name_x-60 < x < qty_x+30:
                continue
            if re.search(r"\bcode\b|наим\.", e.text, re.I):
                columns.setdefault("code",x)
            elif re.search(r"\bsize\b|размер|\bд[уy]\b",e.text,re.I):
                columns.setdefault("size",x)
            elif re.search(r"\bunit\b|ед\.?\s*изм",e.text,re.I):
                columns.setdefault("unit",x)
        def column(e):
            return min(columns,key=lambda key:abs(columns[key]-center(e)[0]))
        quantity_cells = []
        footer_ys = [center(e)[1] for e in items if center(e)[1] > header_y+25 and
                     re.search(r"line\s+number|scheme\s+welding|номер\s+линии|схема\s+свароч|приложен",e.text,re.I)]
        table_bottom = min(footer_ys) if footer_ys else float("inf")
        for e in items:
            x,y = center(e)
            overlaps_qty = box(e)[0] <= qty_x <= box(e)[2] and "|" in e.text
            if y <= header_y+1 or y >= table_bottom or (column(e) != "quantity" and not overlaps_qty):
                continue
            value,unit = _quantity_and_unit(e.text)
            if value:
                quantity_cells.append((y,e,value,unit))
        quantity_cells.sort(key=lambda item:item[0])
        # Eliminate repeated bilingual/overlap readings at the same row center.
        unique = []
        for cell in quantity_cells:
            if unique and abs(unique[-1][0]-cell[0]) < 5 and unique[-1][2] == cell[2]:
                continue
            unique.append(cell)
        for index,(y,qty_e,value,embedded_unit) in enumerate(unique):
            previous_y = unique[index-1][0] if index else header_y
            next_y = unique[index+1][0] if index+1 < len(unique) else y+max(30,(y-previous_y)*1.3)
            # Engineering tables usually align count with the first name line,
            # while the description may wrap down to the following row.
            low = header_y+1 if index == 0 else y-8
            high = min(table_bottom, next_y-8 if index+1 < len(unique) else y+max(18,(y-previous_y)*.8))
            selected = [e for e in items if low <= center(e)[1] < high and center(e)[0] >= name_left and column(e) == "name" and
                        not re.search(r"^(?:KOMГ|.*КОМПОНЕНТА|.*COMPONENT.*)$", e.text, re.I)]
            name = " ".join(e.text for group in _line_groups(selected, **orientation) for e in group)
            if not name:
                continue
            explicit_units = [e.text for e in items if low <= center(e)[1] < high and column(e) == "unit"] if "unit" in columns else []
            unit = next((_unit(u) for u in explicit_units if _unit(u)), _unit(embedded_unit))
            row = _row_from_cells([name,unit,value],{"name":0,"unit":1,"quantity":2},selected+[qty_e],
                                  document_id,page_record.number,side)
            if row:
                # A separately titled size column is explicit dimensional evidence.
                size_items=[e for e in items if low <= center(e)[1] < high and column(e)=="size"] if "size" in columns else []
                for size in size_items:
                    match=re.match(r"\s*(\d+(?:[.,]\d+)?)\s*[xх×]",size.text)
                    if match and not row.diameter:
                        row.diameter=match.group(1)
                        row.evidence.append(size)
                        break
                rows.append(row)
    return rows


def _deduplicate_rows(rows):
    result, seen = [], set()
    for row in rows:
        bbox = _bbox_union(e.bbox for e in row.evidence)
        # Never merge the same material on different pages/locations.
        key = (row.document_id, row.source_page, row.material.casefold(), row.unit,
               row.quantity_detected, row.section, row.coordinates_from, row.coordinates_to,
               round(bbox[1] / 6) if bbox else None)
        if key not in seen:
            seen.add(key)
            result.append(row)
    return result


def _skip_material_tables(page_record: PageRecord) -> bool:
    """Excluded pages remain viewable but never contribute work rows."""
    return page_record.method == 'skipped'


def rebuild_material_rows(document: DocumentRecord) -> list[MaterialRow]:
    """Reparse cached OCR/native pages after rule changes, without rerunning OCR."""
    import fitz
    rows, context = [], {}
    pdf = None
    try:
        if Path(document.path).is_file():
            pdf = fitz.open(document.path)
        for record in document.pages:
            if _skip_material_tables(record):
                continue
            found = []
            if pdf is not None and 0 < record.number <= len(pdf) and any(e.method == "pdf-text" for e in record.evidence):
                page = pdf[record.number-1]
                rotation, matrix = page.rotation, page.rotation_matrix
                try:
                    page.set_rotation(0)
                    found = _native_tables(page, document.id, record.number, matrix, document.name, record.text, context)
                except Exception:
                    found = []
                finally:
                    page.set_rotation(rotation)
            from .table_parser import extract_page_rows
            rows.extend(extract_page_rows(record, document.id, document.name, found))
    finally:
        if pdf is not None:
            pdf.close()
    return _deduplicate_rows(rows)


def extract_document(path: str | Path, *, document_id: str | None = None,
                     ocr: LocalOCREngine | None = None, cancel_event: threading.Event | None = None,
                     progress: Progress | None = None, force_ocr: bool = False,
                     defer_scheme_priority: bool = False) -> DocumentExtraction:
    import fitz
    source = Path(path).expanduser().resolve()
    record = DocumentRecord(id=document_id or uuid4().hex, path=str(source), name=source.name)
    result = DocumentExtraction(record)
    engine = ocr if ocr is not None else LocalOCREngine()
    parent_context = {}
    from .page_routing import RoutingContext, Decision, screen_page
    routing = RoutingContext()
    try:
        digest = hashlib.sha256()
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                if _cancelled(cancel_event):
                    raise OCRCancelled("Извлечение отменено")
                digest.update(chunk)
        record.sha256 = digest.hexdigest()
        with fitz.open(source) as pdf:
            if pdf.needs_pass:
                raise ValueError("PDF защищен паролем; извлечение не выполнено")
            record.page_count = len(pdf)
            if not len(pdf):
                raise ValueError("В PDF нет страниц")
            for number, page in enumerate(pdf, 1):
                if _cancelled(cancel_event):
                    raise OCRCancelled("Извлечение отменено")
                rotation, rotation_matrix = page.rotation, page.rotation_matrix
                page_record = PageRecord(number=number, width=page.rect.width, height=page.rect.height, rotation=rotation)
                record.pages.append(page_record)
                try:
                    def exclude_page(proposal, decision):
                        from .form_parser import _items
                        height = proposal.width if (proposal.rotation+proposal.ocr_rotation)%180 else proposal.height
                        proposal.evidence = [i.evidence for i in _items(proposal) if i.box[1] < height*.4 or i.box[3] > height*.75]
                        proposal.text = '\n'.join(e.text for e in proposal.evidence)
                        proposal.kind,proposal.skip_reason,proposal.rfi_group = decision.kind,decision.reason,decision.group
                        proposal.method = 'skipped'
                        record.pages[-1] = proposal
                        save_screen(record.sha256,proposal)
                        routing.remember(decision)
                        parent_context.clear()
                        _notify(progress,number,len(pdf),f'Страница {number}: исключена — {decision.reason}')

                    screened = None if force_ocr else load_screen(record.sha256,number,record.id)
                    if screened is not None:
                        exclude_page(screened,Decision(screened.kind,screened.skip_reason,screened.rfi_group))
                        continue
                    # Native text/clip boxes are unrotated. Work in that space,
                    # then map all evidence to the original displayed page.
                    page.set_rotation(0)
                    native = _native_evidence(page, record.id, number, rotation_matrix)
                    page_record.evidence = native
                    page_record.method = "pdf-text"
                    orientation = dict(angle=rotation, width=page_record.width, height=page_record.height)
                    page_record.text = _text_from_evidence(native, **orientation)
                    cached = None if force_ocr else load_page(record.sha256,number,record.id)
                    needs_ocr = _requires_ocr(page,native,force_ocr) or cached is not None
                    known = cached if cached is not None else page_record
                    decision = routing.classify(known)
                    if decision.excluded and not force_ocr:
                        exclude_page(known,decision)
                        continue
                    if needs_ocr and cached is None and getattr(engine,'supports_page_screen',False) and engine.available:
                        _notify(progress,number-1,len(pdf),f'Страница {number}: определение типа')
                        page.set_rotation(rotation)
                        try:
                            preview_record,preview_decision = screen_page(page,engine,record.id,number,routing,cancel_event)
                        finally:
                            page.set_rotation(0)
                        if preview_decision.excluded:
                            exclude_page(preview_record,preview_decision)
                            continue
                    if needs_ocr:
                        if cached is not None:
                            page_record = cached
                            record.pages[-1] = cached
                            _notify(progress, number - 1, len(pdf), f"Страница {number}: локальный OCR-кэш")
                        elif not engine.available:
                            page_record.warnings.append(engine.status)
                            page_record.method = "partial"
                        else:
                            if hasattr(engine, "detect_rotation"):
                                _notify(progress, number - 1, len(pdf), f"Страница {number}: проверка ориентации")
                                preview_scale = min(1.5, 1000 / max(page.rect.width, page.rect.height))
                                preview = page.get_pixmap(matrix=fitz.Matrix(preview_scale, preview_scale), alpha=False, colorspace=fitz.csRGB)
                                orientation_kwargs = {"cancel_event": cancel_event}
                                if isinstance(engine, LocalOCREngine):
                                    orientation_kwargs["fallback_angle"] = (-rotation) % 360
                                page_record.ocr_rotation = engine.detect_rotation(preview.tobytes("png"), **orientation_kwargs)
                                if page_record.ocr_rotation:
                                    page_record.warnings.append(f"OCR: направление чтения повернуто на {page_record.ocr_rotation}° против часовой стрелки; оригинал сохранен")
                            found, warnings, failed = _ocr_page(page, engine, record.id, number, rotation_matrix,
                                                                cancel_event, progress, number - 1, len(pdf), image_rotation=page_record.ocr_rotation)
                            page_record.evidence = _deduplicate_evidence(native + found)
                            page_record.warnings.extend(warnings)
                            page_record.method = "partial" if failed else ("pdf-text+ocr" if native else "ocr")
                            orientation["angle"] = (rotation + page_record.ocr_rotation) % 360
                            page_record.text = _text_from_evidence(page_record.evidence, **orientation)
                        save_page(record.sha256, page_record)
                    decision = routing.classify(page_record)
                    if decision.excluded:
                        exclude_page(page_record,decision)
                        continue
                    page_record.kind,page_record.rfi_group = decision.kind,decision.group
                    routing.remember(decision)
                    # Grid tables are preferred. OCR positional fallback is used
                    # only if no native material table was recovered.
                    if not _skip_material_tables(page_record):
                        try:
                            table_rows = _native_tables(page, record.id, number, rotation_matrix, record.name, page_record.text, parent_context) if native else []
                        except Exception as exc:
                            table_rows = []
                            page_record.warnings.append(f"Таблица: структура не восстановлена ({type(exc).__name__}); проверьте строки вручную")
                        from .table_parser import extract_page_rows
                        result.rows.extend(extract_page_rows(page_record, record.id, record.name, table_rows))
                    if not page_record.evidence:
                        page_record.method = "partial"
                    if _cancelled(cancel_event):
                        raise OCRCancelled("Извлечение отменено")
                except OCRCancelled:
                    page_record.method = "partial"
                    page_record.warnings.append("Обработка страницы отменена; результат неполный")
                    raise
                except Exception as exc:
                    page_record.method = "error"
                    page_record.warnings.append(f"Страница не обработана: {type(exc).__name__}: {exc}")
                finally:
                    page.set_rotation(rotation)
                _notify(progress, number, len(pdf), f"Обработана страница {number}/{len(pdf)}: {record.name}")
            record.status = "partial" if any(p.method in {"error", "partial"} for p in record.pages) else "ready"
    except OCRCancelled:
        record.status = "cancelled"
        record.cancelled = result.cancelled = True
        result.warnings.append("Извлечение отменено. Сохранены только полученные фрагменты; результат неполный")
    except Exception as exc:
        record.status = "error"
        result.warnings.append(f"Документ не обработан: {type(exc).__name__}: {exc}")
    from .form_parser import parse_form_candidates
    active_pages = [p for p in record.pages if p.method != 'skipped']
    result.candidates = candidates_from_pages(active_pages)
    seen_candidates = {(c.field, c.value) for c in result.candidates}
    for candidate in parse_form_candidates(active_pages):
        if (candidate.field, candidate.value) not in seen_candidates:
            result.candidates.append(candidate)
            seen_candidates.add((candidate.field, candidate.value))
    from .field_parser import parse_explicit_fields, merge_candidates, section_candidates
    result.candidates.extend(parse_explicit_fields(active_pages))
    from .form_parser import russian_work_name
    for candidate in result.candidates:
        if candidate.field == "work_name":
            candidate.value = russian_work_name(candidate.value) or ""
    result.candidates = [c for c in result.candidates if c.field != "work_name" or c.value]
    result.rows = _deduplicate_rows(result.rows)
    from .form_parser import apply_page_sections
    apply_page_sections(record, result.rows)
    result.candidates.extend(section_candidates(record, result.rows))
    if not result.cancelled and record.pages:
        from .rfi_rules import extract_rfi_fields
        try:
            result.candidates.extend(extract_rfi_fields(record, engine, cancel_event))
            for page_record in record.pages:
                save_page(record.sha256, page_record)
        except OCRCancelled:
            result.cancelled = record.cancelled = True
            record.status = "cancelled"
        except Exception as exc:
            result.warnings.append(f"Реквизиты формы требуют сверки: {type(exc).__name__}: {exc}")
    result.warnings.extend(w for p in record.pages for w in p.warnings)
    record.warnings = list(result.warnings)
    from .material_groups import parse_grouped_material_fields
    from .material_fields import split_field
    from .scheme_coordinates import probe_scheme_coordinates,prefer_scheme_coordinates
    if not result.cancelled and engine.available and hasattr(engine,'recognize_line'):
        try:
            _notify(progress,len(record.pages),record.page_count,'Сверяются координаты и обозначения материалов на схемах')
            probe_scheme_coordinates(record,engine,cancel_event)
        except OCRCancelled:
            result.cancelled=record.cancelled=True
            record.status='cancelled'
        except Exception as exc:
            record.warnings.append(f'Уточнение координат схемы не выполнено: {exc}')
    grouped=parse_grouped_material_fields(record)
    if any(c.field=='material' for c in grouped):
        result.candidates=[c for c in result.candidates if not split_field(c.field)]
    result.candidates.extend(grouped)
    if not result.cancelled:
        from .learning import apply_memory
        try:
            apply_memory(record,result.candidates,result.rows)
        except Exception as exc:
            record.warnings.append(f"Память исправлений не применена: {exc}")
    allowed_pages = {p.number for p in record.pages if p.method != 'skipped'}
    result.candidates = [c for c in result.candidates if not c.evidence or any(e.page in allowed_pages for e in c.evidence)]
    from .rfi_rules import scoped_form_candidates
    from .rfi_lengths import prefer_scheme_lengths
    result.candidates = merge_candidates(scoped_form_candidates([record],prefer_scheme_lengths([record],result.candidates if defer_scheme_priority else
                                         prefer_scheme_coordinates([record],result.candidates))))
    from .scheme_coordinates import scheme_only_candidates
    result.candidates=scheme_only_candidates(record,result.candidates)
    if not result.cancelled:
        from .cloud_config import load_settings
        settings=load_settings()
        if settings['enabled']:
            from .cloud_vision import analyze_document,CloudError
            try:
                if settings.get('provider')=='ollama':
                    from .local_callout_reader import analyze as analyze_document
                result.candidates=analyze_document(record,result.candidates,cancel_event,
                    lambda done,total,message:_notify(progress,done,total,message),settings,force=force_ocr)
                result.candidates=scoped_form_candidates([record],result.candidates)
            except OCRCancelled:
                result.cancelled=record.cancelled=True;record.status='cancelled'
            except Exception as error:
                from .ollama_local import LocalModelError
                message=str(error) if isinstance(error,(CloudError,LocalModelError)) else 'Не удалось завершить визуальную проверку схем'
                record.analysis_note=('Локальный анализ Qwen не выполнен. ' if settings.get('provider')=='ollama' else 'Облачный анализ не выполнен. ')+message
                record.warnings.append(record.analysis_note)
                record.status='partial'
    from .drawing_specs import russian_candidates,russian_name
    result.candidates=russian_candidates(result.candidates)
    for row in result.rows:
        if value:=russian_name(row.material):row.material=value
    # Coordinates are authoritative only on an execution drawing. Never offer
    # RFI description ranges as a fallback for an unreadable drawing.
    result.candidates=scheme_only_candidates(record,result.candidates)
    return result


def extract_documents(paths: Iterable[str | Path], *, ocr: LocalOCREngine | None = None,
                      cancel_event: threading.Event | None = None, progress: Progress | None = None,
                      force_ocr: bool = False) -> Project:
    import fitz
    from .material_fields import max_slot,shift_slots,split_field
    sources = [Path(p) for p in paths]
    engine = ocr if ocr is not None else LocalOCREngine()
    total, counts = 0, []
    for path in sources:
        try:
            with fitz.open(path) as pdf:
                count = len(pdf) if not pdf.needs_pass else 0
        except Exception:
            count = 0
        counts.append(count)
        total += count
    project, completed = Project(), 0
    unowned_material_fields=[]
    for path, count in zip(sources, counts):
        if _cancelled(cancel_event):
            break
        offset = completed
        def report(done, _page_count, message, base=offset):
            _notify(progress, base + done, total, message)
        result = extract_document(path, ocr=engine, cancel_event=cancel_event, progress=report,
                                  force_ocr=force_ocr, defer_scheme_priority=True)
        project.documents.append(result.document)
        if not any((p:=split_field(c.field)) and p[0]=='material' for c in result.candidates):
            unowned_material_fields.extend(c for c in result.candidates if split_field(c.field))
            result.candidates=[c for c in result.candidates if not split_field(c.field)]
        shift_slots(result.candidates,max_slot(project.candidates))
        project.candidates.extend(result.candidates)
        project.rows.extend(result.rows)
        completed += len(result.document.pages) if result.cancelled else count
        if result.cancelled:
            break
    if not any((p:=split_field(c.field)) and p[0]=='material' for c in project.candidates):
        project.candidates.extend(unowned_material_fields)
    from .material_groups import project_design_fields
    from .field_parser import merge_candidates
    design=project_design_fields(project.documents,project.candidates)
    from .learning import apply_memory
    if not _cancelled(cancel_event):
        for document in project.documents:
            subset=[c for c in design if any(e.document_id==document.id for e in c.evidence)]
            if subset:
                try:apply_memory(document,subset,[],group_candidates=project.candidates)
                except Exception as error:document.warnings.append(f'Память проектных объемов не применена: {error}')
                project.candidates.extend(subset)
    from .scheme_coordinates import prefer_scheme_coordinates
    from .rfi_rules import scoped_form_candidates
    project.candidates=merge_candidates(scoped_form_candidates(project.documents,
                        prefer_scheme_coordinates(project.documents,[*project.candidates,*design])))
    from .material_fields import VERSION as MATERIAL_FIELDS_VERSION
    project.material_fields_version=MATERIAL_FIELDS_VERSION
    project.supplied_fields_initialized=True
    _notify(progress, min(completed, total), total, "Обработка отменена" if _cancelled(cancel_event) else "Извлечение завершено; требуется проверка")
    return project
