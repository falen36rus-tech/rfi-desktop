"""Read the small checkboxes in the two horizontal rows on civil RFI forms."""

from itertools import combinations

import fitz
import numpy as np
from PIL import Image

from .rfi_rules import (
    _CHECKBOX_PDF_REASON, detect_checkboxes, display_box, form_captions, format_checkbox_display,
)

_ORDERS = {
    'control_point': ('H', 'W', 'S', 'R'),
    'inspection_location': ('Склад', 'Площадка', 'Лаборатория', 'Другое'),
}
_LOCATION_LABELS = {
    'Склад': r'\bshop\b|склад',
    'Площадка': r'\bsite\b|площадка',
    'Лаборатория': r'\blab[oо]rat[oо]ry\b|лаборатория',
    'Другое': r'\b[oо]ther\b|другое',
}


def _option_label(field, text):
    if field == 'control_point':
        clean = text.strip(' □☐☑☒✓✔:/.×xх').upper().replace('Н', 'H').replace('Ѕ', 'S')
        if clean in {'RH', 'HE', 'HЕ'}:
            return 'H'
        if clean == 'OS':
            return 'S'
        return clean if clean in _ORDERS[field] else ''
    values = [key for key, pattern in _LOCATION_LABELS.items() if re.search(pattern, text, re.I)]
    return values[0] if len(values) == 1 else ''


def _label_distance(box, item):
    y = (box[1] + box[3]) / 2
    dx = item.box[0] - box[0]
    dy = abs((item.box[1] + item.box[3]) / 2 - y)
    if -3 <= dx <= 29 and dy <= 9:
        return max(0, dx - (box[2] - box[0])) + dy * 2
    return None


def _choose_row(field, boxes, items):
    labels = [(label, item) for item in items if (label := _option_label(field, item.text))]
    options = _ORDERS[field]
    best = None
    boxes = sorted(boxes, key=lambda pair: pair[0][0])
    for row in combinations(boxes, len(options)):
        centers = [(box[1] + box[3]) / 2 for box, _ in row]
        if max(centers) - min(centers) > 10 or any(b[0] - a[0] < 28 for (a, _), (b, _) in zip(row, row[1:])):
            continue
        distances = []
        mismatches = 0
        for expected, (box, _) in zip(options, row):
            nearby = [(distance, label) for label, item in labels if (distance := _label_distance(box, item)) is not None]
            if nearby:
                distance, label = min(nearby)
                if label != expected:
                    mismatches += 1
                else:
                    distances.append(distance)
        if mismatches or len(distances) < 2:
            continue
        rank = (len(distances), -sum(distances), -(max(centers) - min(centers)))
        if best is None or rank > best[0]:
            best = rank, row
    return best


def _checkbox_region(items, field, width, height):
    labels = form_captions(items, field)
    if not labels:
        return None
    # Bilingual captions are in the left table cell. Keep the first group
    # together and leave extra vertical room for a slanted or staggered row.
    first = min(labels, key=lambda item: item.box[1])
    labels = [item for item in labels if abs(item.box[0] - first.box[0]) < 25 and item.box[1] < first.box[1] + 20]
    x = max(item.box[2] for item in labels) + 1
    top = max(0, first.box[1] - 5)
    bottom = min(height, max(item.box[3] for item in labels) + 7)
    return (x, top, width * .99, bottom) if x < width * .8 else None


def _checkbox_image(source, page, region, scale):
    angle = (page.rotation + page.ocr_rotation) % 360
    rect = fitz.Rect(display_box(page, region)) & source.rect
    pixels = source.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, alpha=False, colorspace=fitz.csRGB)
    image = Image.frombytes('RGB', (pixels.width, pixels.height), pixels.samples)
    return image.rotate(angle, expand=True) if angle else image


def _printed_marker_boxes(items):
    point = next((item for item in items if re.fullmatch(r'R\s*[HН]', item.text.strip(), re.I)), None)
    site = next((item for item in items if re.match(r'^R\s+Site\b', item.text.strip(), re.I)), None)
    if not point or not site or not 10 < site.box[1] - point.box[1] < 36:
        return {}
    # Some versions of the form display the same 'R' glyph in place of
    # the selected square in both rows. Require both instances.
    return {field: (item.box[0], item.box[1], item.box[0] + (item.box[3] - item.box[1]) * .7, item.box[3])
            for field, item in (('control_point', point), ('inspection_location', site))}


def _closed_mark_near_label(image, scale, region, item, reference):
    x0, y0, _, _ = region
    local_gray = np.asarray(image.convert('L'))
    ink = local_gray < 175
    height, width = ink.shape
    expected_y = (reference[1] + reference[3]) / 2 - y0
    size = (reference[2] - reference[0] + reference[3] - reference[1]) / 2
    best = None
    for side in (size - .5, size, size + .5):
        n = round(side * scale)
        band = max(2, round(n * .19))
        margin = max(2, round(n * .27))
        for left in range(round((item.box[0] - x0 - 7) * scale),
                          round((item.box[0] - x0 + 4) * scale), 2):
            for top in range(round((expected_y - side / 2 - 3) * scale),
                             round((expected_y - side / 2 + 3) * scale), 2):
                if left < 0 or top < 0 or left + n > width or top + n > height:
                    continue
                square = ink[top:top+n, left:left+n]
                borders = (square[:band].any(axis=0), square[-band:].any(axis=0),
                           square[:, :band].any(axis=1), square[:, -band:].any(axis=1))
                coverage = min(edge.mean() for edge in borders)
                score = float(square[margin:-margin, margin:-margin].mean())
                if coverage < .80 or score < .22 or score > .8:
                    continue
                outside = square.sum()
                quality = (coverage, -abs(score - .48), -outside)
                box = (x0 + left/scale, y0 + top/scale, x0 + (left+n)/scale, y0 + (top+n)/scale)
                if best is None or quality > best[0]:
                    best = quality, (box, score)
    return best[1] if best else None


def _read_civil_checkbox_row(source, page, items, field, marker):
    angle = (page.rotation + page.ocr_rotation) % 360
    width, height = (page.height, page.width) if angle % 180 else (page.width, page.height)
    region = _checkbox_region(items, field, width, height)
    if region is None:
        return []
    x, y, _, _ = region
    best = None
    for scale in (5, 7, 3):
        image = _checkbox_image(source, page, region, scale)
        local = (0, 0, image.width / scale, image.height / scale)
        boxes = detect_checkboxes(image, local, scale, min_side=3.1)
        boxes = [((box[0] + x, box[1] + y, box[2] + x, box[3] + y), score) for box, score in boxes]
        if len(boxes) > 20:
            continue
        resolved = _choose_row(field, boxes, items)
        if marker and region[0] <= marker[0] and region[1] <= marker[1] <= region[3]:
            # Keep the explicit glyph only when the three other squares
            # are found and confirmed empty in their printed positions.
            symbol = _choose_row(field, [(box, score) for box, score in boxes if score <= .075] + [(marker, .30)], items)
            if symbol and any(box == marker for box, _ in symbol[1]):
                resolved = symbol
        if not resolved and scale == 7 and field == 'control_point' and len(boxes) >= 3:
            empty = [(box, score) for box, score in boxes if score <= .075]
            h = next((item for item in items if _option_label(field, item.text) == 'H'
                      and region[0] < item.box[0] < region[2] and region[1] < item.box[1] < region[3]), None)
            if h and len(empty) >= 3:
                reference = min((box for box, _ in empty), key=lambda box: abs(h.box[0] - box[0]))
                recovered = _closed_mark_near_label(image, scale, region, h, reference)
                if recovered:
                    resolved = _choose_row(field, empty + [recovered], items)
        if resolved and (best is None or resolved[0] > best[0]):
            best = resolved
    if not best:
        return []
    row = best[1]
    if any(.075 < score < .16 for _, score in row):
        return []
    return [(value, box) for value, (box, score) in zip(_ORDERS[field], row) if score >= .16]


def _civil_checkbox_candidates(document, cancel_event):
    if not document.path:
        return []
    output = []
    with fitz.open(document.path) as pdf:
        for page in document.pages:
            if cancel_event is not None and cancel_event.is_set():
                break
            if page.method in {'skipped', 'error'} or page.kind == 'diagram':
                continue
            items = _page_items(page)
            if not any(_RFI_CAPTION.match(item.text) for item in items):
                continue
            markers = _printed_marker_boxes(items)
            for field in _ORDERS:
                marked = _read_civil_checkbox_row(pdf[page.number - 1], page, items, field, markers.get(field))
                if marked:
                    value = format_checkbox_display(field, {option for option, _ in marked})
                    sources = [Evidence(document.id, page.number, tuple(display_box(page, box)),
                                        option, 'checkbox-image') for option, box in marked]
                    output.append(Candidate(field, value, sources, True, _CHECKBOX_PDF_REASON))
    return output


_civil_form_before_checkbox_rows = apply_civil_form


def apply_civil_form(result, engine=None, cancel_event=None):
    candidates = _civil_form_before_checkbox_rows(result, engine, cancel_event)
    try:
        checks = _civil_checkbox_candidates(result.document, cancel_event)
    except (OSError, ValueError, RuntimeError):
        return candidates
    fields = {c.field for c in checks}
    return [c for c in candidates if c.field not in fields] + checks
