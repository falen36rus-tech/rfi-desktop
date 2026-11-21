"""Versioned, reviewable 1C exchange model. No network or guessed 1C identifiers."""
import hashlib
import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation

SCHEMA = 'cc7.rfi/1'
STATE_KEY = '_transfer_state'
REF_FIELDS = ('rfi_number', 'inspector', 'inspector_position', 'brigade', 'quality_plan',
              'work_name', 'inspection_status')
LABELS = dict(zip(REF_FIELDS, ('Номер RFI', 'Инспектор по качеству', 'Должность инспектора',
                              'Бригада', 'План качества', 'Наименование работ', 'Статус проверки')))


def normalized(value):
    return re.sub(r'[^\w]', '', unicodedata.normalize('NFKC', str(value)).casefold())


def slot_key(base, slot):
    return base + (f'__{slot}' if slot != 1 else '')


def read_state(header):
    try:
        value = json.loads(header.get(STATE_KEY, '{}'))
        if isinstance(value, dict) and value.get('rfi') == header.get('rfi_number', ''):
            return value
    except (ValueError, TypeError):
        pass
    return {'rfi': header.get('rfi_number', ''), 'sections': {}, 'materials': {}, 'references': {}}


def accepted_rows(header):
    """Only actual accepted requisites; never candidates, cache or empty scaffolding."""
    sections, materials = {}, {}
    for key, raw in header.items():
        value = str(raw or '').strip()
        if not value or key.startswith('_'):
            continue
        match = re.fullmatch(r'(section_from|section_to|section_coordinate_from|section_coordinate_to)(?:__(\d+))?', key)
        if match:
            base, slot = match.groups()
            sections.setdefault(int(slot or 1), {})[base] = value
        match = re.fullmatch(r'(material|material_size|material_unit|quantity_design|quantity_rfi|coordinates_from|coordinates_to)(?:__(\d+))?', key)
        if match:
            base, slot = match.groups()
            materials.setdefault(int(slot or 1), {})[base] = value
    return (dict(sorted(sections.items())),
            {n: row for n, row in sorted(materials.items()) if row.get('material')})


def load_catalog(path):
    """Catalog export is a proposed app contract, not a claimed standard 1C format."""
    from pathlib import Path
    raw = Path(path).read_bytes()
    if len(raw) > 32 * 1024 * 1024:
        raise ValueError('Справочник 1С превышает 32 МБ.')
    data = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(data, dict) or data.get('schema') != 'cc7.catalog/1':
        raise ValueError('Нужна выгрузка справочников формата cc7.catalog/1.')
    indexes = {}
    for kind in ('sections', 'groups', 'materials'):
        rows = data.setdefault(kind, [])
        if not isinstance(rows, list):
            raise ValueError('Ожидается список: ' + kind)
        index = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'].strip():
                raise ValueError('У каждой строки нужен непустой строковый id: ' + kind)
            if row['id'] in index:
                raise ValueError('Повторяется id: ' + row['id'])
            for field in ('name', 'code', 'section_id', 'group_id', 'unit', 'rd', 'coordinates_from', 'coordinates_to'):
                if field in row and not isinstance(row[field], str):
                    raise ValueError(f'{kind}: {field} должен быть строкой.')
            if 'aliases' in row and (not isinstance(row['aliases'], list) or any(not isinstance(x, str) for x in row['aliases'])):
                raise ValueError(f'{kind}: aliases должен быть списком строк.')
            index[row['id']] = row
        indexes[kind] = index
    for row in data['sections']:
        if not all(isinstance(row.get(k), str) and row[k].strip() for k in ('from', 'to')):
            raise ValueError('У участка нужны from и to.')
    for row in data['groups']:
        if row.get('section_id') not in indexes['sections'] or not row.get('code'):
            raise ValueError('У группы нужны существующий section_id и code.')
    for row in data['materials']:
        if row.get('group_id') not in indexes['groups'] or not row.get('name') or not row.get('unit'):
            raise ValueError('У материала нужны существующий group_id, name и unit.')
    refs = data.setdefault('references', {})
    if not isinstance(refs, dict):
        raise ValueError('references должен быть объектом.')
    for field, rows in refs.items():
        if not isinstance(rows, list) or any(not isinstance(r, dict) or
                not isinstance(r.get('id'), str) or not r['id'].strip() or
                not isinstance(r.get('name'), str) or not r['name'].strip() or
                not isinstance(r.get('aliases', []), list) or
                any(not isinstance(x, str) for x in r.get('aliases', [])) for r in rows):
            raise ValueError('Некорректный справочник: ' + field)
        if len({r['id'] for r in rows}) != len(rows):
            raise ValueError('Повторяются идентификаторы: ' + field)
    data['_fingerprint'] = hashlib.sha256(raw).hexdigest()
    return data


def unique_match(rows, value, name='name'):
    candidates = [r for r in rows if normalized(value) and normalized(value) in
                  {normalized(r.get(name, '')), *(normalized(x) for x in r.get('aliases', []))}]
    return candidates[0] if len(candidates) == 1 else None


def auto_bind(header, state, catalog):
    """Exact, unique matches only. Numbering of sections and materials is independent."""
    sections, materials = accepted_rows(header)
    result = json.loads(json.dumps(state))
    result.setdefault('sections', {})
    result.setdefault('materials', {})
    result.setdefault('references', {})
    sec_index = {r['id']: r for r in catalog.get('sections', [])}
    groups = {r['id']: r for r in catalog.get('groups', [])}
    for slot, row in sections.items():
        binding = result['sections'].setdefault(str(slot), {})
        # A changed accepted endpoint invalidates a previous manual mapping.
        signature = [row.get('section_from', ''), row.get('section_to', '')]
        if binding.get('accepted') != signature:
            binding.clear()
        binding['accepted'] = signature
        if binding.get('target_id') not in sec_index:
            binding.pop('target_id', None)
        if not binding.get('target_id') and not binding.get('manual'):
            found = [r for r in sec_index.values() if
                     normalized(r['from']) == normalized(signature[0]) and
                     normalized(r['to']) == normalized(signature[1])]
            rd = normalized(header.get('common_E', ''))
            if len(found) > 1 and rd:
                found = [r for r in found if normalized(r.get('rd', '')) == rd]
            if len(found) == 1:
                binding['target_id'] = found[0]['id']
    for slot, row in materials.items():
        binding = result['materials'].setdefault(str(slot), {})
        signature = [row['material'], row.get('material_size', ''), row.get('material_unit', '')]
        if binding.get('accepted') != signature:
            binding.clear()
        binding['accepted'] = signature
        if binding.get('section_slot') not in sections:
            binding.pop('section_slot', None)
            binding.pop('target_id', None)
        if len(sections) == 1 and not binding.get('section_slot') and not binding.get('manual'):
            binding['section_slot'] = next(iter(sections))
        scope = binding.get('section_slot')
        section_id = result['sections'].get(str(scope), {}).get('target_id')
        rows = [m for m in catalog.get('materials', []) if
                (scope is None or groups[m['group_id']]['section_id'] == section_id)]
        if binding.get('target_id') not in {r['id'] for r in rows}:
            binding.pop('target_id', None)
        if not binding.get('target_id') and not binding.get('manual'):
            found = unique_match(rows, row['material'])
            if found:
                owner = groups[found['group_id']]['section_id']
                scopes = [n for n in sections if result['sections'].get(str(n), {}).get('target_id') == owner]
                if len(scopes) == 1:
                    binding.update(target_id=found['id'], section_slot=scopes[0])
    for field in REF_FIELDS:
        value = header.get(field, '')
        previous = result['references'].get(field, {})
        if previous.get('value') == value and any(r['id'] == previous.get('id') for r in catalog.get('references', {}).get(field, [])):
            continue
        found = unique_match(catalog.get('references', {}).get(field, []), value)
        result['references'][field] = {'value': value, 'id': found['id'] if found else ''}
    result['rfi'] = header.get('rfi_number', '')
    return result


def decimal_text(value):
    text = str(value if value is not None else '').strip().replace('\u00a0', '').replace(' ', '').replace(',', '.')
    if not text:
        return None
    if not re.fullmatch(r'\d+(?:\.\d+)?', text):
        raise ValueError('Ожидается неотрицательное число')
    try:
        number = Decimal(text)
        if not number.is_finite():
            raise ValueError('Число не является конечным')
    except InvalidOperation as exc:
        raise ValueError('Некорректное число') from exc
    return format(number, 'f')


def build_package(header, state, catalog, document_id=''):
    """Make a deterministic content-addressed draft; problems never silently disappear."""
    state = auto_bind(header, state, catalog)
    sections, materials = accepted_rows(header)
    issues, warnings = [], []
    raw = {k: str(v) for k, v in header.items() if not k.startswith('_') and str(v or '').strip()}
    payload = {'schema': SCHEMA, 'rfi_number': raw.get('rfi_number', ''),
               'control_type': state.get('control_type', ''), 'accepted_requisites': raw,
               'references': {}, 'sections': [], 'unassigned_materials': []}
    if not payload['rfi_number']:
        issues.append('Не принят номер RFI.')
    if payload['control_type'] not in ('acceptance', 'operational', 'incoming'):
        issues.append('Не выбран вид контроля.')
    if not sections:
        issues.append('Нет принятых участков.')
    if not catalog.get('_fingerprint'):
        issues.append('Не подключена выгрузка объектов 1С; идентификаторы не сопоставлены.')
    sec_index = {r['id']: r for r in catalog.get('sections', [])}
    groups = {r['id']: r for r in catalog.get('groups', [])}
    mat_index = {r['id']: r for r in catalog.get('materials', [])}
    section_payload = {}
    used_sections, used_materials = set(), set()
    for slot, row in sections.items():
        target_id = state['sections'].get(str(slot), {}).get('target_id', '')
        target = sec_index.get(target_id, {})
        item = {'key': f'section:{slot}', 'target_id': target_id,
                'from': row.get('section_from', ''), 'to': row.get('section_to', ''),
                'coordinates_from': row.get('section_coordinate_from', ''),
                'coordinates_to': row.get('section_coordinate_to', ''),
                'rd': target.get('rd', ''), 'groups': []}
        if not item['from'] or not item['to']:
            issues.append(f'Участок {slot}: не заполнены оба конца.')
        if not target:
            issues.append(f'Участок {slot}: не выбран объект 1С.')
        elif target_id in used_sections:
            issues.append(f'Участок {slot}: объект 1С выбран повторно.')
        used_sections.add(target_id)
        for field in ('coordinates_from', 'coordinates_to'):
            if not item[field]:
                warnings.append(f'Участок {slot}: отсутствуют координаты {"от" if field.endswith("from") else "до"}.')
            elif target.get(field) and normalized(item[field]) != normalized(target[field]):
                warnings.append(f'Участок {slot}: координаты отличаются от выгрузки 1С. Принятое значение сохранено.')
        section_payload[slot] = item
        payload['sections'].append(item)
    for slot, row in materials.items():
        binding = state['materials'].get(str(slot), {})
        scope = binding.get('section_slot')
        target = mat_index.get(binding.get('target_id'), {})
        group = groups.get(target.get('group_id'), {})
        material = {'key': f'material:{slot}', 'target_id': target.get('id', ''),
                    'name': row['material'], 'size': row.get('material_size', ''),
                    'unit': row.get('material_unit', ''), 'quantity_design': None, 'quantity_rfi': None,
                    'coordinates_from': row.get('coordinates_from', ''),
                    'coordinates_to': row.get('coordinates_to', '')}
        for field in ('quantity_design', 'quantity_rfi'):
            try:
                material[field] = decimal_text(row.get(field))
            except ValueError:
                issues.append(f'Материал {slot}: некорректный объём по {"РД" if field == "quantity_design" else "RFI"}.')
        if material['quantity_design'] is None and target.get('quantity_design') is not None:
            try:
                material['quantity_design'] = decimal_text(target['quantity_design'])
            except ValueError:
                issues.append(f'Материал {slot}: некорректный объём по РД в выгрузке 1С.')
        if material['quantity_rfi'] is None:
            issues.append(f'Материал {slot}: не принят объём по RFI.')
        if not material['unit']:
            issues.append(f'Материал {slot}: не принята единица измерения.')
        elif target and normalized(material['unit']) != normalized(target['unit']):
            issues.append(f'Материал {slot}: единица отличается от 1С ({target["unit"]}).')
        if material['quantity_design'] is not None and material['quantity_rfi'] is not None and Decimal(material['quantity_design']) != Decimal(material['quantity_rfi']):
            warnings.append(f'Материал {slot}: объём по РД {material["quantity_design"]}, по RFI {material["quantity_rfi"]}.')
        section = section_payload.get(scope)
        if not section:
            issues.append(f'Материал {slot}: не выбран участок.')
        if not target or not section or group.get('section_id') != section['target_id']:
            issues.append(f'Материал {slot}: не выбрана соответствующая строка материала в группе работ 1С.')
            payload['unassigned_materials'].append(material)
            continue
        if target['id'] in used_materials:
            issues.append(f'Материал {slot}: строка 1С выбрана повторно.')
        used_materials.add(target['id'])
        parent = next((g for g in section['groups'] if g['target_id'] == group['id']), None)
        if parent is None:
            parent = {'target_id': group['id'], 'code': group['code'], 'name': group.get('name', ''), 'materials': []}
            section['groups'].append(parent)
        parent['materials'].append(material)
    for field in REF_FIELDS:
        if raw.get(field):
            ref = state['references'].get(field, {})
            payload['references'][field] = {'name': raw[field], 'id': ref.get('id', '')}
            if not ref.get('id'):
                issues.append('Не сопоставлен справочник 1С: ' + LABELS[field])
    if not materials:
        warnings.append('Нет принятых материалов. Допустимость зависит от вида работ в 1С.')
    payload['catalog_fingerprint'] = catalog.get('_fingerprint', '')
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    payload['request_id'] = hashlib.sha256(encoded.encode()).hexdigest()
    payload['validation'] = {'ready_for_contract': not issues, 'errors': issues, 'warnings': warnings,
                             'note': 'Подготовка по договорённому формату приложения. Совместимость с конфигурацией 1С требует проверки принимающей стороны.'}
    return payload, state
