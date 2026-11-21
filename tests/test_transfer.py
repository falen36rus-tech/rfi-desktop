import importlib.util
import json
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location('transfer_test', Path(__file__).parents[1] / 'src/rfi_desktop/transfer.py')
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)


@pytest.fixture
def header():
    return {'rfi_number': 'RFI-EXAMPLE', 'section_from': 'VP-018', 'section_to': 'SUMP-16',
            'section_coordinate_from': '13А+32.551 — 11Б+84.65',
            'section_coordinate_to': '13А+32.551 — 11Б+85.80',
            'material': 'Кольцо тестовое', 'quantity_design': '8', 'quantity_rfi': '10', 'material_unit': 'шт',
            '_common_file_state': '{"private":"not exported"}'}


@pytest.fixture
def catalog(tmp_path):
    data = {'schema': 'cc7.catalog/1',
            'sections': [{'id': 'test-section', 'from': 'VP-018', 'to': 'SUMP-16', 'rd': 'TEST-RD'}],
            'groups': [{'id': 'test-group', 'section_id': 'test-section', 'code': 'TEST-1470'}],
            'materials': [{'id': 'test-row', 'group_id': 'test-group', 'name': 'Кольцо тестовое', 'unit': 'шт', 'quantity_design': '8'}],
            'references': {'rfi_number': [{'id': 'test-rfi', 'name': 'RFI-EXAMPLE'}]}}
    path = tmp_path / 'catalog.json'
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return t.load_catalog(path)


def prepared(header, catalog):
    return t.build_package(header, {**t.read_state(header), 'control_type': 'acceptance'}, catalog)


def test_hierarchy_and_distinct_quantities(header, catalog):
    p, _ = prepared(header, catalog)
    assert not p['validation']['errors']
    material = p['sections'][0]['groups'][0]['materials'][0]
    assert (material['quantity_design'], material['quantity_rfi']) == ('8', '10')
    assert p['validation']['warnings']
    assert '32.551' in p['sections'][0]['coordinates_from']
    assert '_common_file_state' not in p['accepted_requisites']


def test_repeat_same_content_same_request_across_documents(header, catalog):
    state = {**t.read_state(header), 'control_type': 'acceptance'}
    a, _ = t.build_package(header, state, catalog, 'computer-a')
    b, _ = t.build_package(header, state, catalog, 'computer-b')
    assert a['request_id'] == b['request_id']
    header['quantity_rfi'] = '11'
    c, _ = t.build_package(header, state, catalog)
    assert c['request_id'] != a['request_id']


def test_ambiguous_material_never_guessed(header, catalog):
    catalog['materials'].append({**catalog['materials'][0], 'id': 'test-row-other'})
    p, _ = prepared(header, catalog)
    assert len(p['unassigned_materials']) == 1
    assert not p['validation']['ready_for_contract']


def test_many_sections_do_not_follow_material_number(header, catalog):
    header.update(section_from__2='C', section_to__2='D')
    catalog['sections'].append({'id': 'test-second-section', 'from': 'C', 'to': 'D'})
    catalog['groups'].append({'id': 'test-second-group', 'section_id': 'test-second-section', 'code': 'SECOND'})
    catalog['materials'][0]['group_id'] = 'test-second-group'
    p, state = prepared(header, catalog)
    assert state['materials']['1']['section_slot'] == 2
    assert not p['sections'][0]['groups']
    assert p['sections'][1]['groups'][0]['materials'][0]['name'] == 'Кольцо тестовое'


def test_reaccept_edit_invalidates_manual_link(header, catalog):
    p, state = prepared(header, catalog)
    state['materials']['1']['manual'] = True
    header['material'] = 'Совсем другой материал'
    p, state = t.build_package(header, state, catalog)
    assert 'target_id' not in state['materials']['1']
    assert p['unassigned_materials'][0]['name'] == 'Совсем другой материал'


def test_deleted_requisites_never_exported(header, catalog):
    p, state = prepared(header, catalog)
    del header['material']
    p, _ = t.build_package(header, state, catalog)
    assert not p['sections'][0]['groups'] and not p['unassigned_materials']


def test_reference_alias_does_not_rewrite_pdf_number(header, catalog):
    catalog['references']['rfi_number'][0].update(name='DIFFERENT-1C-NUMBER', aliases=['RFI-EXAMPLE'])
    p, _ = prepared(header, catalog)
    assert p['references']['rfi_number']['id'] == 'test-rfi'
    assert p['rfi_number'] == 'RFI-EXAMPLE'


def test_missing_catalog_is_explicit_draft(header):
    p, _ = prepared(header, {})
    assert not p['validation']['ready_for_contract']
    assert len(p['unassigned_materials']) == 1
    assert not p['unassigned_materials'][0]['target_id']


def test_duplicate_and_broken_parent_catalog_rejected(tmp_path):
    path = tmp_path / 'bad.json'
    path.write_text(json.dumps({'schema': 'cc7.catalog/1', 'groups': [{'id': 'x', 'section_id': 'missing', 'code': 'a'}]}))
    with pytest.raises(ValueError):
        t.load_catalog(path)
    path.write_text(json.dumps({'schema': 'cc7.catalog/1', 'sections': [{'id': 'x'}, {'id': 'x'}]}))
    with pytest.raises(ValueError):
        t.load_catalog(path)


@pytest.mark.parametrize('bad', ['1+2', '-2', 'NaN', '1.2.3'])
def test_bad_numbers_not_submitted(header, catalog, bad):
    header['quantity_rfi'] = bad
    p, _ = prepared(header, catalog)
    assert not p['validation']['ready_for_contract']


def test_rfi_change_discards_previous_bindings(header, catalog):
    p, state = prepared(header, catalog)
    header[t.STATE_KEY] = json.dumps(state)
    header['rfi_number'] = 'RFI-DIFFERENT'
    assert not t.read_state(header)['materials']


def test_zero_is_not_unknown(header, catalog):
    assert t.decimal_text(0) == '0'
    assert t.decimal_text(None) is None
    header.pop('quantity_design')
    catalog['materials'][0]['quantity_design'] = 0
    p, _ = prepared(header, catalog)
    assert p['sections'][0]['groups'][0]['materials'][0]['quantity_design'] == '0'


def test_explicit_unassign_is_preserved(header, catalog):
    _, state = prepared(header, catalog)
    state['materials']['1'].update(section_slot=None, target_id='', manual=True)
    p, state = t.build_package(header, state, catalog)
    assert state['materials']['1'].get('section_slot') is None
    assert p['unassigned_materials']
