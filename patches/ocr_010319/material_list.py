from decimal import Decimal


_RUSSIAN_ITEM = re.compile(
    r'^\s*(?:\d+[.)]\s*)?(?P<kind>футляр|отвод|опорно[\s-]+направляющ\w*\s+кольц\w*|'
    r'манжет\w*|труба|тройник|муфта|переход\w*|задвижка|фланец|клапан)\b', re.I)
_ITEM_COUNT = re.compile(r'(\d+(?:[.,]\d+)?)\s*(?:шт\.?|pcs\b|[рp][сc][сcsѕ]\b)', re.I)
_ITEM_LENGTH = re.compile(r'\bL\s*=\s*(\d+(?:[.,]\d+)?)\s*[мm]\b', re.I)
_ITEM_SIZE = re.compile(r'(\d+(?:[.,]\d+)?)\s*([×xх/])\s*(\d+(?:[.,]\d+)?)', re.I)


def _listed_material(line):
    match = _RUSSIAN_ITEM.match(line)
    if match:
        kind = match['kind'].casefold()
        kind = 'кольцо' if kind.startswith('опорно') else 'манжета' if kind.startswith('манжет') else kind
        return kind, line[match.start('kind'):].strip(), True
    # The Russian counterpart can be missed entirely by OCR. A 90-degree
    # welded pipe fitting with a stated size supplies the missing item.
    if re.match(r'^\s*welded\s+s[ec][a-z]{1,3}less\s+st[ec][ec]l\s+pipe\s+fitting\s+90\s*[-°]', line, re.I):
        if size := _ITEM_SIZE.search(line):
            count = _ITEM_COUNT.search(line)
            name = 'Отвод стальной бесшовный приварной 90° ' + size[0]
            return 'отвод', name + (f' {count[1]} шт' if count else ''), False
    return None


def _supplied_material_lines(pages):
    from .supplied_fields import supplied_blocks, _lines, _END

    previous_had_cell = False
    for page in pages:
        if page.method == 'skipped' or page.kind != 'rfi':
            previous_had_cell = False
            continue
        blocks = list(supplied_blocks(page))
        if blocks:
            for block in blocks:
                yield from _lines(page, block)
        elif previous_had_cell:
            # The form continues on the next sheet without repeating the cell caption.
            groups = _line_groups(page.evidence, angle=(page.rotation + page.ocr_rotation) % 360,
                                  width=page.width, height=page.height)
            for group in groups:
                line = ' '.join(e.text for e in group)
                if _END.search(line):
                    break
                yield line, list(group)
        previous_had_cell = bool(blocks)


def _reconcile_listed_materials(result):
    from .material_fields import split_field, field_key
    from .models import Candidate

    listed = {}
    translations = {}
    for line, evidence in _supplied_material_lines(result.document.pages):
        item = _listed_material(line)
        if item is None:
            continue
        kind, value, russian = item
        target = listed if russian else translations
        identity = re.sub(r'[^а-яa-z0-9]', '', value.casefold())
        target.setdefault((kind, identity), (value, evidence))
    # A short or incomplete list cannot replace the normal PDF extraction.
    if len(listed) < 2:
        return
    kinds = {kind for kind, _ in listed}
    listed.update((key, entry) for key, entry in translations.items() if key[0] not in kinds)
    candidates = [c for c in result.candidates if not split_field(c.field)]
    for slot, ((kind, identity), (value, evidence)) in enumerate(listed.items(), 1):
        count = _ITEM_COUNT.search(value)
        length = _ITEM_LENGTH.search(value)
        name = re.sub(r'[,; ]*(?:\d+(?:[.,]\d+)?\s*(?:шт\.?|pcs|[рp][сc][сcsѕ])\b).*$', '', value, flags=re.I)
        if length:
            name = name[:length.start()].rstrip(',; ')
        reason = 'Отдельная позиция из перечня «Поставляемый материал»'
        candidates.append(Candidate(field_key('material', slot), name.strip(), evidence, True, reason))
        if size := _ITEM_SIZE.search(name):
            dimension = size[1] + ('/' if size[2] == '/' else ' × ') + size[3]
            candidates.append(Candidate(field_key('material_size', slot), dimension.replace('.', ','), evidence, True, reason))
        amount = count or length
        if amount:
            quantity = format(Decimal(amount[1].replace(',', '.')), 'f').replace('.', ',')
            candidates.append(Candidate(field_key('quantity_rfi', slot), quantity, evidence, True, reason))
            candidates.append(Candidate(field_key('material_unit', slot), 'шт' if count else 'м', evidence, True, reason))
        old_slots = set()
        for candidate in result.candidates:
            field = split_field(candidate.field)
            if not field or field[0] != 'material':
                continue
            old = _listed_material(candidate.value)
            if old and old[0] == kind and re.sub(r'[^а-яa-z0-9]', '', old[1].casefold()) == identity:
                old_slots.add(field[1])
        if len(old_slots) == 1:
            from dataclasses import replace
            old_slot = next(iter(old_slots))
            for candidate in result.candidates:
                field = split_field(candidate.field)
                if field and field[1] == old_slot and field[0] in {
                    'quantity_design', 'coordinates_from', 'coordinates_to', 'scheme_point', 'segment_section'
                }:
                    candidates.append(replace(candidate, field=field_key(field[0], slot, field[2])))
    result.candidates = candidates


_extract_before_material_list = extract_document


def extract_document(*args, **kwargs):
    result = _extract_before_material_list(*args, **kwargs)
    if not result.cancelled:
        _reconcile_listed_materials(result)
    return result
