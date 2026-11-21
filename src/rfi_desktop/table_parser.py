"""Material tables with different column orders and explicit quantified lists."""
from __future__ import annotations

import re

from .form_parser import _items, _without_overlay_duplicates


def spatial_rows(page, document_id, document_name):
    from .extraction import _header_columns, _quantity_and_unit, _row_from_cells, _unit
    items = _without_overlay_duplicates(_items(page))
    headers = []
    for item in items:
        fields = _header_columns([item.text])
        if fields:
            # One physical caption must not represent several unrelated columns.
            key = next((k for k in ("coordinates_from", "coordinates_to", "section", "work_name", "diameter", "unit", "quantity", "rfi", "design", "name") if k in fields), None)
            if key:
                headers.append((item, key))
        elif re.fullmatch(r'(?:код|code|поз\.?|position|масса.*|weight.*)', item.text, re.I):
            headers.append((item, "_ignore"))
    output, used = [], []
    for anchor, key in headers:
        if key != "name":
            continue
        cy = (anchor.box[1]+anchor.box[3])/2
        height = max(8, anchor.box[3]-anchor.box[1])
        band = [(i, k) for i, k in headers if abs((i.box[1]+i.box[3])/2-cy) < max(25, height*2)]
        fields = {k for _, k in band}
        if not fields.intersection({"quantity", "rfi", "design"}):
            continue
        header_bottom = max(i.box[3] for i, _ in band)
        if any(abs(cy-y) < 25 for y in used):
            continue
        used.append(cy)
        # Bilingual stacked captions identify a single column.
        columns = []
        for item, field in sorted(band, key=lambda p: p[0].box[0]):
            center = (item.box[0]+item.box[2])/2
            if any(field == k and abs(center-x) < 35 for x, k in columns):
                continue
            columns.append((center, field))
        columns.sort()
        def column(item):
            x = (item.box[0]+item.box[2])/2
            return min(range(len(columns)), key=lambda n: abs(columns[n][0]-x))
        bottom = min((i.box[1] for i, k in headers if k == "name" and i.box[1] > header_bottom+25), default=float("inf"))
        stops = [i.box[1] for i in items if i.box[1] > header_bottom+25
                 and re.search(r'^(?:result\s+of\s+inspection|результат\s+инспекции|comments|комментарии|inspected\s+by|проверено|итого|total|line\s+number|номер\s+линии|scheme\s+welding|схема\s+свароч|приложен|припожен)\b', i.text, re.I)]
        bottom = min([bottom, *stops])
        quantities = []
        for item in items:
            if not header_bottom < item.box[1] < bottom:
                continue
            index = column(item)
            if columns[index][1] not in {"quantity", "rfi", "design"}:
                continue
            number, unit = _quantity_and_unit(item.text)
            if number:
                y = (item.box[1]+item.box[3])/2
                if not any(abs(y-other[0]) < 5 and index == other[2] for other in quantities):
                    quantities.append((y, item, index, number, unit))
        quantities.sort(key=lambda q:q[0])
        anchors = []
        for q in quantities:
            if not anchors or abs(anchors[-1][0]-q[0]) >= 6:
                anchors.append(q)
        for n, (y, quantity_item, _, _, _) in enumerate(anchors):
            previous = anchors[n-1][0] if n else header_bottom
            following = anchors[n+1][0] if n+1 < len(anchors) else y+max(30, y-previous)
            low = (previous+y)/2 if n else header_bottom
            high = min(bottom, (y+following)/2)
            cells = [[] for _ in columns]
            sources = []
            for item in sorted(items, key=lambda i:(i.box[1],i.box[0])):
                if low < (item.box[1]+item.box[3])/2 < high:
                    cells[column(item)].append(item.text)
                    sources.append(item.evidence)
            values = [" ".join(parts) for parts in cells]
            mapping = {key: index for index, (_, key) in enumerate(columns) if key != "_ignore"}
            if not any(_quantity_and_unit(values[mapping[key]])[0] for key in ('quantity','design','rfi') if key in mapping):
                continue
            row = _row_from_cells(values, mapping, sources, document_id, page.number, "")
            if row:
                output.append(row)
    return output


def quantified_lines(page, document_id):
    from .extraction import _diameter, _unit
    from .models import MaterialRow
    material = r'труб|отвод|фланец|кольц|манжет|задвиж|клапан|переход|тройник|футляр|опор|муфт|кабел|pipe|elbow|flange|collar|valve|reducer|coupling|cable|\bcase\b|\btee\b|rings?|\bcuff\b'
    tail = re.compile(r'(?:^|[—–;,|:]\s*|\bL\s*=\s*|\bкол(?:ичество|[ .-]*во)\s*[:=]\s*|\s+)(\d+(?:[.,]\d+)?)\s*(шт\.?|[pр][cс][sс]?\.?|м[²³23]?|m[²³23]?|кг|kg|компл\.?)\s*$', re.I)
    rows = []
    items = sorted(_without_overlay_duplicates(_items(page)), key=lambda i:(i.box[1],i.box[0]))
    for item in items:
        text = item.text
        sources = [item.evidence]
        if len(text) > 400:
            continue
        match = tail.search(text)
        if not match:
            continue
        name = text[:match.start()].strip(' ;:—–-')
        if not re.search(material, name, re.I):
            previous = [i for i in items if 0 <= item.box[1]-i.box[3] < 18 and abs(i.box[0]-item.box[0]) < 30
                        and re.search(material, i.text, re.I) and not tail.search(i.text)]
            if not previous:
                continue
            prev = max(previous, key=lambda i:i.box[1])
            name = prev.text+' '+name
            sources.insert(0,prev.evidence)
        if len(name) < 4 or re.search(r'наименование|description|результат|result|сертификат|certificate', name, re.I):
            continue
        raw_unit = match.group(2)
        unit = _unit(raw_unit.translate(str.maketrans('рсРС','pcPC')))
        rows.append(MaterialRow(document_id=document_id, source_page=page.number, material=name,
                                quantity_detected=match.group(1), unit=unit, diameter=_diameter(name),
                                evidence=sources))
    from .extraction import _bbox_union
    unique = []
    for row in rows:
        box = _bbox_union(e.bbox for e in row.evidence)
        twin = None
        for other in unique:
            other_box = _bbox_union(e.bbox for e in other.evidence)
            if box and other_box and row.quantity_detected == other.quantity_detected and row.unit == other.unit:
                area = max(1, (box[2]-box[0])*(box[3]-box[1]))
                overlap = max(0,min(box[2],other_box[2])-max(box[0],other_box[0]))*max(0,min(box[3],other_box[3])-max(box[1],other_box[1]))
                if overlap/area > .5:
                    twin = other
                    break
        if twin:
            twin.evidence.extend(row.evidence)
        else:
            unique.append(row)
    rows = unique
    # A bilingual material list can repeat the same item in English and Russian.
    # Merge only a unique pair with exactly matching numbers, category and count.
    categories = [(r'труб|pipe','pipe'),(r'футляр|\bcase\b','case'),(r'тройник|\btee\b','tee'),
                  (r'кольц|rings?|collar','ring'),(r'манжет|cuff','cuff')]
    grouped = {}
    for row in rows:
        kind = next((kind for pattern,kind in categories if re.search(pattern,row.material,re.I)),None)
        numbers = tuple(re.findall(r'\d+(?:[.,]\d+)?',row.material.replace(',','.')))
        key = kind, numbers, row.quantity_detected
        if kind:
            grouped.setdefault(key,[]).append(row)
    removed = set()
    for group in grouped.values():
        if len(group) != 2:
            continue
        russian = [row for row in group if len(re.findall('[А-Яа-яЁё]',row.material)) > len(re.findall('[A-Za-z]',row.material))]
        if len(russian) != 1:
            continue
        target = russian[0]
        other = next(row for row in group if row is not target)
        if target.unit and other.unit and target.unit != other.unit:
            continue
        target.unit = target.unit or other.unit
        target.evidence.extend(other.evidence)
        removed.add(id(other))
    rows = [row for row in rows if id(row) not in removed]
    return rows


def extract_page_rows(page, document_id, document_name, native_rows=()):
    if page.method == 'skipped':
        return []
    from .extraction import _rows_from_positioned_text, _bbox_union
    # Original drawing parser remains a fallback for complex wrapped specifications.
    positioned = _rows_from_positioned_text(page, document_id, document_name)
    # Prefer the detailed drawing layout where it has explicit quantity anchors.
    # The general parser handles layouts the drawing parser does not recognize.
    table_rows = [*native_rows, *(positioned or spatial_rows(page, document_id, document_name))]
    table_boxes = [_bbox_union(e.bbox for e in row.evidence) for row in table_rows]
    lines = []
    for row in quantified_lines(page, document_id):
        box = _bbox_union(e.bbox for e in row.evidence)
        if box and any(other and min(box[3],other[3]) > max(box[1],other[1])
                       and min(box[2],other[2]) > max(box[0],other[0]) for other in table_boxes):
            continue
        lines.append(row)
    candidates = [*table_rows, *lines]
    output = []
    for row in candidates:
        box = _bbox_union(e.bbox for e in row.evidence)
        duplicate = False
        for existing in output:
            other = _bbox_union(e.bbox for e in existing.evidence)
            if not box or not other or existing.quantity_detected != row.quantity_detected or existing.unit != row.unit:
                continue
            overlap = min(box[3],other[3])-max(box[1],other[1])
            a = re.sub(r'\W+', '', row.material.casefold())
            b = re.sub(r'\W+', '', existing.material.casefold())
            if overlap > 0 and min(box[2],other[2]) > max(box[0],other[0]):
                duplicate = True
                # Preserve explicit cell values discovered by the complementary parser.
                for key in ('diameter','section','coordinates_from','coordinates_to','work_name'):
                    if not getattr(existing,key) and getattr(row,key):
                        setattr(existing,key,getattr(row,key))
                break
        if not duplicate:
            output.append(row)
    return output
