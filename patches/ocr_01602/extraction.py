"""Read factual pipe lengths and casing spans from a profile table."""

from contextvars import ContextVar
from .page_routing import _cyr as _profile_cyr

_profile_source_path = ContextVar('profile_source_path', default=None)
_extract_before_factual_lengths = extract_document
_presented_before_factual_lengths = _presented_materials

_PROFILE_MATERIAL = re.compile(
    r'(т[рp][уy][б6b][аоo]|ф[уy]тля[рp])\s*'
    r'[ØøФф∅⌀0ОΦ$]?\s*(\d{2,4})\s*[xх×]\s*(\d+(?:[.,]\d+)?)(?![\d.,])', re.I,
)


def _profile_material_code(value):
    return value.strip().upper().translate(str.maketrans({'А': 'A', 'В': 'B', 'Б': 'B'}))


def _profile_legend(page):
    items = _profile_items(page)
    headings = [item for item in items if _LEGEND_TITLE.search(item.text)]
    products, codes, sources = defaultdict(set), {}, []
    for item in items:
        if headings and not any(title.box[0] - 20 <= item.box[0] <= title.box[2] + 55
                                and title.box[1] <= item.box[1] <= title.box[3] + 170 for title in headings):
            continue
        match = _PROFILE_MATERIAL.search(item.text)
        if not match:
            continue
        kind = 'Футляр' if match[1][0].casefold() == 'ф' else 'Труба'
        label = f'{kind} Ø{match[2]}×{match[3].replace(".", ",")}'
        products[kind].add(label)
        sources.append(item.evidence)
        markers = [other for other in items if re.fullmatch(r'[A-ZА-ЯЁ]', other.text.strip(), re.I)
                   and 0 <= item.box[0] - other.box[2] <= 75
                   and abs(sum(item.box[1::2]) - sum(other.box[1::2])) <= 14]
        inline = re.match(r'^\s*([A-ZА-ЯЁ])\s*[-—–]', item.text, re.I)
        for code in [*(marker.text.strip() for marker in markers), *([inline[1]] if inline else [])]:
            key = _profile_material_code(code)
            if key in codes and codes[key] != kind:
                codes[key] = None
            else:
                codes[key] = kind
    return {kind: next(iter(labels)) for kind, labels in products.items() if len(labels) == 1}, codes, sources


def _factual_length_items(page):
    items = _profile_items(page)
    labels = [item for item in items if re.search(r'ф[ао]ктическ\w*\s+длин[аоы]', _profile_cyr(item.text))]
    if len(labels) != 1:
        return None
    label = labels[0]
    center = sum(label.box[1::2]) / 2
    height = label.box[3] - label.box[1]
    tolerance = max(10, height * 1.4)
    numbers = [item for item in items if item.box[0] > label.box[2] + 2
               and abs(sum(item.box[1::2]) / 2 - center) <= tolerance
               and re.fullmatch(r'\s*\d+(?:[.,]\d{1,3})?\s*', item.text)
               and Decimal(item.text.strip().replace(',', '.')) > 0]
    # Scans are slightly skewed. Fit the factual row itself rather than
    # admitting neighbouring slope values or displacement-arrow numbers.
    anchors = [item for item in numbers if re.search(r'[.,]', item.text)] or numbers
    lines = [(0., center)]
    for left in anchors:
        lx, ly = sum(left.box[::2]) / 2, sum(left.box[1::2]) / 2
        for right in anchors:
            rx, ry = sum(right.box[::2]) / 2, sum(right.box[1::2]) / 2
            if rx - lx < 35:
                continue
            slope = (ry - ly) / (rx - lx)
            offset = ly - slope * lx
            if abs(slope) <= .035 and abs(slope * label.box[2] + offset - center) <= height * .65:
                lines.append((slope, offset))
    def line_score(line):
        slope, offset = line
        matches = [item for item in anchors if abs(sum(item.box[1::2]) / 2 - slope * sum(item.box[::2]) / 2 - offset) <= 2.5]
        return len(matches), -abs(slope * label.box[2] + offset - center)
    slope, offset = max(lines, key=line_score)
    numbers = [item for item in numbers if abs(sum(item.box[1::2]) / 2 - slope * sum(item.box[::2]) / 2 - offset) <= 2.5]
    columns = _profile_node_columns(page)
    if len(columns) >= 2:
        left = min(item.box[0] for item in columns[0])
        right = max(item.box[2] for item in columns[-1])
        numbers = [item for item in numbers if left - 2 <= sum(item.box[::2]) / 2 <= right + 2]
    numbers.sort(key=lambda item: item.box[0])
    unique = []
    for item in numbers:
        if unique and abs(sum(item.box[::2]) - sum(unique[-1].box[::2])) < 8:
            continue
        unique.append(item)
    return (label, unique) if unique else None


def _material_cell_edges(page, label):
    path = _profile_source_path.get()
    if not path:
        return []
    import cv2
    import numpy as np
    import fitz
    with fitz.open(path) as pdf:
        source = pdf[page.number - 1]
        source.set_rotation((-page.ocr_rotation) % 360)
        clip = fitz.Rect(label.box[2] + 1, label.box[1] - 4, source.rect.width * .94, label.box[3] + 4) & source.rect
        if clip.is_empty:
            return []
        scale = 3
        pix = source.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False, colorspace=fitz.csGRAY)
        gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        binary = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY_INV)[1]
        columns = np.flatnonzero((binary > 0).sum(axis=0) >= pix.height * .72)
        groups = []
        for column in columns:
            if groups and column <= groups[-1][-1] + 2:
                groups[-1].append(int(column))
            else:
                groups.append([int(column)])
        return [(sum(group) / len(group) + pix.x) / scale for group in groups]


def _factual_profile_volumes(page):
    if not _PROFILE_TITLE.search(page.text) and not _PROFILE_NODE_ROW.search(page.text):
        return None
    measured = _factual_length_items(page)
    products, codes, legend = _profile_legend(page)
    if measured is None or 'Труба' not in products:
        return None
    label, numbers = measured
    amounts = [(item, Decimal(item.text.strip().replace(',', '.'))) for item in numbers]
    totals = [(products['Труба'], sum((amount for _, amount in amounts), Decimal(0)))]
    sources = [label.evidence, *(item.evidence for item, _ in amounts), *legend]
    items = _profile_items(page)
    material_rows = [item for item in items if re.search(r'обозн[ао]чени[ея]\s+труб', item.text, re.I)]
    if 'Футляр' in products:
        if len(material_rows) != 1 or not codes:
            return None  # Never interpret an unread casing as zero metres.
        row = material_rows[0]
        markers = [item for item in items if item.box[0] > row.box[2]
                   and abs(sum(item.box[1::2]) - sum(row.box[1::2])) <= 18
                   and _profile_material_code(item.text) in codes]
        try:
            edges = _material_cell_edges(page, row)
        except (OSError, ValueError, RuntimeError):
            return None
        if len(edges) < 2:
            return None
        cells = {}
        for marker in markers:
            center = sum(marker.box[::2]) / 2
            cell = next(((left, right) for left, right in zip(edges, edges[1:]) if left <= center <= right), None)
            kind = codes[_profile_material_code(marker.text)]
            if cell and kind:
                if cell in cells and cells[cell] != kind:
                    return None
                cells[cell] = kind
        casing = Decimal(0)
        for item, amount in amounts:
            center = sum(item.box[::2]) / 2
            matches = [(cell, kind) for cell, kind in cells.items() if cell[0] - 2 <= center <= cell[1] + 2]
            if len(matches) != 1:
                return None
            if matches[0][1] == 'Футляр':
                casing += amount
        if casing <= 0:
            return None
        totals.append((products['Футляр'], casing))
        sources.extend(marker.evidence for marker in markers)
    text = '; '.join(f'{material} — {amount:.2f} м'.replace('.', ',') for material, amount in totals)
    return text, sources


def _presented_materials(page):
    presented = _presented_before_factual_lengths(page)
    products, _, legend = _profile_legend(page)
    if presented:
        value, evidence = presented
        for kind, product in products.items():
            value = re.sub(r'(?<![\wØ])' + kind + r'(?=\s+—)', product, value)
        # The explicitly presented span can be shorter than the whole profile.
        # Keep that printed scope; total factual rows only when no total is given.
        return value, [*evidence, *legend]
    return _factual_profile_volumes(page)


def extract_document(*args, **kwargs):
    token = _profile_source_path.set(args[0] if args else kwargs.get('path'))
    try:
        return _extract_before_factual_lengths(*args, **kwargs)
    finally:
        _profile_source_path.reset(token)
